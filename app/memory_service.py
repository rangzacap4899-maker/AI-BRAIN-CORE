"""Domain logic for the memory engine."""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import activity, config, conflicts, embeddings, search
from .auth import Actor, ensure_project_access
from .db import utcnow

EDITABLE_FIELDS = {
    "project_id",
    "layer",
    "kind",
    "title",
    "content",
    "summary",
    "tags",
    "confidence",
    "status",
    "importance",
    "source_type",
    "source_ref",
    "source_agent",
    "author",
    "pinned",
}

VALID_STATUS = {"active", "superseded", "archived", "disputed"}


class MemoryError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def serialize(row: sqlite3.Row | dict) -> dict:
    data = dict(row)
    data.pop("embedding", None)
    try:
        data["tags"] = json.loads(data.get("tags") or "[]")
    except json.JSONDecodeError:
        data["tags"] = []
    data["pinned"] = bool(data.get("pinned"))
    return data


def _content_hash(title: str, content: str) -> str:
    return hashlib.sha256(f"{title.strip()}\n{content.strip()}".encode("utf-8")).hexdigest()[:32]


def _normalize_tags(tags) -> list[str]:
    if tags is None:
        return []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",")]
    cleaned = []
    for tag in tags:
        tag = str(tag).strip().lower()
        if tag and tag not in cleaned:
            cleaned.append(tag[:40])
    return cleaned[:12]


def _validate_common(data: dict) -> None:
    layer = data.get("layer")
    if layer and layer not in config.LAYERS:
        raise MemoryError(f"Unknown layer '{layer}'. Expected one of: {', '.join(config.LAYERS)}")
    kind = data.get("kind")
    if kind and kind not in config.KINDS:
        raise MemoryError(f"Unknown kind '{kind}'. Expected one of: {', '.join(config.KINDS)}")
    status_value = data.get("status")
    if status_value and status_value not in VALID_STATUS:
        raise MemoryError(f"Unknown status '{status_value}'.")
    if data.get("title") is not None and not str(data["title"]).strip():
        raise MemoryError("Title is required.")
    if data.get("content") is not None and not str(data["content"]).strip():
        raise MemoryError("Content is required.")
    if data.get("confidence") is not None:
        data["confidence"] = max(0.0, min(1.0, float(data["confidence"])))
    if data.get("importance") is not None:
        data["importance"] = max(1, min(5, int(data["importance"])))


def _ensure_project(conn: sqlite3.Connection, project_id: str | None) -> None:
    if project_id in (None, ""):
        return
    row = conn.execute("SELECT id FROM projects WHERE id = ?", (project_id,)).fetchone()
    if not row:
        raise MemoryError(f"Project '{project_id}' does not exist.", 404)


def _embedding_for(title: str, content: str, summary: str, tags: list[str]):
    vec, model = embeddings.embed_text(embeddings.memory_text(title, content, tags, summary))
    return embeddings.to_blob(vec), model


def _auto_links(conn: sqlite3.Connection, memory: sqlite3.Row, max_links: int = 3) -> list[str]:
    """Link a new memory to its nearest neighbours inside the same project."""
    if not memory["embedding"]:
        return []
    base = embeddings.from_blob(memory["embedding"])
    rows = conn.execute(
        "SELECT id, embedding FROM memories WHERE id != ? AND project_id IS ? "
        "AND status = 'active' AND embedding IS NOT NULL",
        (memory["id"], memory["project_id"]),
    ).fetchall()
    scored = []
    for row in rows:
        vec = embeddings.from_blob(row["embedding"])
        if vec.shape == base.shape:
            sim = float(base @ vec)
            if sim >= 0.24:
                scored.append((sim, row["id"]))
    scored.sort(reverse=True)
    linked = []
    for sim, other_id in scored[:max_links]:
        cur = conn.execute(
            "INSERT OR IGNORE INTO memory_links(id, from_id, to_id, relation, weight, created_at) "
            "VALUES (?, ?, ?, 'related', ?, ?)",
            (f"lnk_{uuid.uuid4().hex[:10]}", memory["id"], other_id, round(sim, 3), utcnow()),
        )
        if cur.rowcount:
            linked.append(other_id)
    return linked


def _supersede_previous_status(conn: sqlite3.Connection, memory: sqlite3.Row) -> list[str]:
    """A new 'status' note in a project retires the previous active status note."""
    if memory["layer"] != "episodic" or memory["kind"] != "status" or not memory["project_id"]:
        return []
    old = conn.execute(
        "SELECT id FROM memories WHERE project_id = ? AND layer = 'episodic' AND kind = 'status' "
        "AND status = 'active' AND id != ? ORDER BY updated_at DESC",
        (memory["project_id"], memory["id"]),
    ).fetchall()
    retired = []
    for row in old:
        conn.execute(
            "UPDATE memories SET status = 'superseded', updated_at = ? WHERE id = ?", (utcnow(), row["id"])
        )
        conn.execute(
            "INSERT OR IGNORE INTO memory_links(id, from_id, to_id, relation, weight, created_at) "
            "VALUES (?, ?, ?, 'supersedes', 1.0, ?)",
            (f"lnk_{uuid.uuid4().hex[:10]}", memory["id"], row["id"], utcnow()),
        )
        retired.append(row["id"])
    return retired


def create_memory(conn: sqlite3.Connection, actor: Actor, payload: dict) -> dict:
    data = {k: v for k, v in payload.items() if k in EDITABLE_FIELDS and v is not None}
    _validate_common(data)
    if "title" not in data or "content" not in data:
        raise MemoryError("Both 'title' and 'content' are required.")
    project_id = data.get("project_id") or None
    _ensure_project(conn, project_id)
    ensure_project_access(actor, project_id)

    layer = data.get("layer", "semantic")
    kind = data.get("kind") or config.LAYER_DEFAULT_KIND.get(layer, "fact")
    title = str(data["title"]).strip()[:200]
    content = str(data["content"]).strip()
    summary = str(data.get("summary") or "").strip()[:400]
    tags = _normalize_tags(data.get("tags"))
    digest = _content_hash(title, content)

    duplicate = conn.execute(
        "SELECT * FROM memories WHERE content_hash = ? AND status = 'active' AND project_id IS ?",
        (digest, project_id),
    ).fetchone()
    if duplicate:
        activity.log(
            conn, actor, "dedupe", memory_id=duplicate["id"], project_id=project_id,
            detail=f"Identical memory already exists: {duplicate['title']}",
        )
        conn.commit()
        return {"memory": serialize(duplicate), "duplicate": True, "conflicts": [], "links": []}

    blob, model = _embedding_for(title, content, summary, tags)
    now = utcnow()
    mem_id = f"mem_{uuid.uuid4().hex[:12]}"
    conn.execute(
        """
        INSERT INTO memories(
            id, project_id, layer, kind, title, content, summary, tags, confidence, status,
            importance, source_type, source_ref, source_agent, author, pinned, created_at,
            updated_at, last_verified_at, access_count, content_hash, embedding, embedding_model
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?, ?, NULL, 0, ?, ?, ?)
        """,
        (
            mem_id,
            project_id,
            layer,
            kind,
            title,
            content,
            summary,
            json.dumps(tags, ensure_ascii=False),
            float(data.get("confidence", 0.7)),
            int(data.get("importance", 3)),
            data.get("source_type", "agent"),
            str(data.get("source_ref") or "")[:500],
            data.get("source_agent") or actor.name,
            data.get("author") or actor.name,
            1 if data.get("pinned") else 0,
            now,
            now,
            digest,
            blob,
            model,
        ),
    )
    memory = conn.execute("SELECT * FROM memories WHERE id = ?", (mem_id,)).fetchone()

    duplicate_of_links = _auto_links(conn, memory)
    retired = _supersede_previous_status(conn, memory)
    detected = conflicts.detect(conn, memory)
    conn.execute(
        "INSERT INTO memory_versions(id, memory_id, version, snapshot, edited_by, edited_at, change_note) "
        "VALUES (?, ?, 1, ?, ?, ?, 'created')",
        (f"ver_{uuid.uuid4().hex[:10]}", mem_id, json.dumps(serialize(memory), ensure_ascii=False), actor.name, now),
    )
    activity.log(
        conn, actor, "create", memory_id=mem_id, project_id=project_id,
        detail=f"[{layer}/{kind}] {title}",
    )
    conn.commit()
    return {
        "memory": serialize(conn.execute("SELECT * FROM memories WHERE id = ?", (mem_id,)).fetchone()),
        "duplicate": False,
        "conflicts": detected,
        "links": duplicate_of_links,
        "superseded": retired,
    }


def get_memory(conn: sqlite3.Connection, memory_id: str, actor: Actor, track: bool = True) -> dict:
    row = conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
    if not row:
        raise MemoryError("Memory not found.", 404)
    ensure_project_access(actor, row["project_id"])

    if track:
        conn.execute(
            "UPDATE memories SET access_count = access_count + 1 WHERE id = ?", (memory_id,)
        )
        activity.log(conn, actor, "read", memory_id=memory_id, project_id=row["project_id"],
                     detail=f"Read: {row['title']}")
        conn.commit()

    data = serialize(row)
    if track:
        data["access_count"] = int(row["access_count"] or 0) + 1
    links = conn.execute(
        "SELECT l.*, m.title AS title, m.layer AS layer, m.kind AS kind, "
        "CASE WHEN l.from_id = ? THEN 'out' ELSE 'in' END AS direction "
        "FROM memory_links l JOIN memories m ON m.id = CASE WHEN l.from_id = ? THEN l.to_id ELSE l.from_id END "
        "WHERE l.from_id = ? OR l.to_id = ?",
        (memory_id, memory_id, memory_id, memory_id),
    ).fetchall()
    data["links"] = [dict(link) for link in links]
    data["versions"] = [
        dict(v)
        for v in conn.execute(
            "SELECT version, edited_by, edited_at, change_note FROM memory_versions "
            "WHERE memory_id = ? ORDER BY version DESC",
            (memory_id,),
        ).fetchall()
    ]
    data["conflicts"] = [
        dict(c)
        for c in conn.execute(
            "SELECT * FROM conflicts WHERE (memory_a = ? OR memory_b = ?) AND status = 'open'",
            (memory_id, memory_id),
        ).fetchall()
    ]
    project = conn.execute("SELECT name, slug FROM projects WHERE id = ?", (row["project_id"],)).fetchone()
    data["project_name"] = project["name"] if project else None
    data["project_slug"] = project["slug"] if project else None
    return data


def update_memory(conn: sqlite3.Connection, actor: Actor, memory_id: str, patch: dict, change_note: str = "") -> dict:
    row = conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
    if not row:
        raise MemoryError("Memory not found.", 404)
    ensure_project_access(actor, row["project_id"])

    data = {k: v for k, v in patch.items() if k in EDITABLE_FIELDS}
    _validate_common(data)
    if "project_id" in data:
        data["project_id"] = data["project_id"] or None
        _ensure_project(conn, data["project_id"])
        ensure_project_access(actor, data["project_id"])

    next_values = dict(row)
    next_values.update(data)
    if "tags" in data:
        next_values["tags"] = json.dumps(_normalize_tags(data["tags"]), ensure_ascii=False)
    if "pinned" in data:
        next_values["pinned"] = 1 if data["pinned"] else 0

    changed = {k: v for k, v in data.items() if row[k] != next_values[k]}
    if not changed:
        return {"memory": serialize(row), "changed": [], "conflicts": []}

    now = utcnow()
    affected = {"title", "content", "tags", "summary", "project_id"}
    if affected & set(changed):
        next_values["content_hash"] = _content_hash(next_values["title"], next_values["content"])
        blob, model = _embedding_for(
            next_values["title"],
            next_values["content"],
            next_values["summary"],
            json.loads(next_values["tags"] or "[]"),
        )
        next_values["embedding"] = blob
        next_values["embedding_model"] = model
    if "status" in changed and changed["status"] == "active":
        next_values["last_verified_at"] = now

    max_version = conn.execute(
        "SELECT COALESCE(MAX(version), 0) FROM memory_versions WHERE memory_id = ?", (memory_id,)
    ).fetchone()[0]
    conn.execute(
        "INSERT INTO memory_versions(id, memory_id, version, snapshot, edited_by, edited_at, change_note) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            f"ver_{uuid.uuid4().hex[:10]}",
            memory_id,
            max_version + 1,
            json.dumps(serialize(row), ensure_ascii=False),
            actor.name,
            now,
            change_note or f"updated: {', '.join(sorted(changed))}",
        ),
    )

    assignments = ["updated_at = ?"]
    values: list = [now]
    for field in changed:
        assignments.append(f"{field} = ?")
        values.append(next_values[field])
    if "content_hash" in next_values and affected & set(changed):
        assignments.append("content_hash = ?")
        values.append(next_values["content_hash"])
        assignments.append("embedding = ?")
        values.append(next_values["embedding"])
        assignments.append("embedding_model = ?")
        values.append(next_values["embedding_model"])
    if "last_verified_at" in next_values and changed.get("status") == "active":
        assignments.append("last_verified_at = ?")
        values.append(next_values["last_verified_at"])
    values.append(memory_id)
    conn.execute(f"UPDATE memories SET {', '.join(assignments)} WHERE id = ?", values)

    updated = conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
    detected = conflicts.detect(conn, updated) if affected & set(changed) else []
    activity.log(
        conn, actor, "update", memory_id=memory_id, project_id=updated["project_id"],
        detail=f"Changed {', '.join(sorted(changed))}: {updated['title']}",
    )
    conn.commit()
    return {
        "memory": serialize(conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()),
        "changed": sorted(changed),
        "conflicts": detected,
    }


def verify_memory(conn: sqlite3.Connection, actor: Actor, memory_id: str) -> dict:
    row = conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
    if not row:
        raise MemoryError("Memory not found.", 404)
    ensure_project_access(actor, row["project_id"])
    now = utcnow()
    conn.execute(
        "UPDATE memories SET last_verified_at = ?, updated_at = ?, status = CASE WHEN status = 'disputed' THEN 'active' ELSE status END "
        "WHERE id = ?",
        (now, now, memory_id),
    )
    activity.log(conn, actor, "verify", memory_id=memory_id, project_id=row["project_id"],
                 detail=f"Verified: {row['title']}")
    conn.commit()
    return get_memory(conn, memory_id, actor, track=False)


def delete_memory(conn: sqlite3.Connection, actor: Actor, memory_id: str, hard: bool = False) -> dict:
    row = conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
    if not row:
        raise MemoryError("Memory not found.", 404)
    ensure_project_access(actor, row["project_id"])
    if hard:
        conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
        action = "delete"
    else:
        conn.execute("UPDATE memories SET status = 'archived', updated_at = ? WHERE id = ?", (utcnow(), memory_id))
        action = "archive"
    activity.log(conn, actor, action, memory_id=memory_id, project_id=row["project_id"],
                 detail=f"{'Hard deleted' if hard else 'Archived'}: {row['title']}")
    conn.commit()
    return {"deleted": True, "hard": hard, "id": memory_id}


def list_memories(
    conn: sqlite3.Connection,
    *,
    project_id: str | None = None,
    layer: str | None = None,
    layer_in: list[str] | None = None,
    kind: str | None = None,
    status: str | None = "active",
    tag: str | None = None,
    q: str | None = None,
    sort: str = "updated",
    limit: int = 50,
    offset: int = 0,
    allowed_projects: set[str] | None = None,
) -> dict:
    clauses: list[str] = []
    params: list = []
    if project_id:
        clauses.append("m.project_id = ?")
        params.append(project_id)
    if layer:
        clauses.append("m.layer = ?")
        params.append(layer)
    if layer_in:
        clauses.append(f"m.layer IN ({','.join('?' * len(layer_in))})")
        params.extend(layer_in)
    if kind:
        clauses.append("m.kind = ?")
        params.append(kind)
    if status and status != "all":
        clauses.append("m.status = ?")
        params.append(status)
    if tag:
        clauses.append("m.tags LIKE ?")
        params.append(f'%"{tag.lower()}"%')
    if q:
        clauses.append("(lower(m.title) LIKE ? OR lower(m.content) LIKE ?)")
        params.extend([f"%{q.lower()}%", f"%{q.lower()}%"])
    if allowed_projects is not None:
        clauses.append(f"(m.project_id IS NULL OR m.project_id IN ({','.join('?' * len(allowed_projects))}))")
        params.extend(sorted(allowed_projects))

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    order = {
        "updated": "m.updated_at DESC",
        "created": "m.created_at DESC",
        "confidence": "m.confidence DESC, m.updated_at DESC",
        "importance": "m.importance DESC, m.updated_at DESC",
        "title": "m.title COLLATE NOCASE ASC",
    }.get(sort, "m.updated_at DESC")

    total = conn.execute(f"SELECT COUNT(*) FROM memories m {where}", params).fetchone()[0]
    rows = conn.execute(
        f"SELECT m.*, p.name AS project_name, p.accent AS project_accent FROM memories m "
        f"LEFT JOIN projects p ON p.id = m.project_id {where} ORDER BY {order} LIMIT ? OFFSET ?",
        [*params, max(1, min(limit, 200)), max(0, offset)],
    ).fetchall()
    return {"items": [serialize(row) for row in rows], "total": total, "limit": limit, "offset": offset}


def search_memories(
    conn: sqlite3.Connection,
    actor: Actor,
    query: str,
    *,
    project_id: str | None = None,
    layer: str | None = None,
    kind: str | None = None,
    status: str | None = None,
    limit: int = 25,
    mode: str = "hybrid",
    allowed_projects: set[str] | None = None,
) -> dict:
    if not query.strip():
        return {"query": query, "items": [], "count": 0}
    items = search.hybrid_search(
        conn, query, project_id=project_id, layer=layer, kind=kind, status=status, limit=limit * 3, mode=mode
    )
    if allowed_projects is not None:
        items = [i for i in items if i.get("project_id") in allowed_projects or i.get("project_id") is None]
    items = items[:limit]
    conn.execute(
        "UPDATE memories SET access_count = access_count + 1 WHERE id IN (%s)"
        % ",".join("?" * len(items)),
        [i["id"] for i in items],
    ) if items else None
    activity.log(
        conn, actor, "search", project_id=project_id,
        detail=f"'{query[:80]}' → {len(items)} hits ({mode})",
        commit=True,
    )
    return {"query": query, "items": items, "count": len(items), "mode": mode}


def projects_with_stats(conn: sqlite3.Connection, allowed_projects: set[str] | None = None) -> list[dict]:
    projects = conn.execute("SELECT * FROM projects ORDER BY updated_at DESC").fetchall()
    out = []
    for project in projects:
        if allowed_projects is not None and project["id"] not in allowed_projects:
            continue
        counts = conn.execute(
            "SELECT layer, COUNT(*) AS n FROM memories WHERE project_id = ? AND status != 'archived' GROUP BY layer",
            (project["id"],),
        ).fetchall()
        layers = {row["layer"]: row["n"] for row in counts}
        total = sum(layers.values())
        open_conflicts = conn.execute(
            "SELECT COUNT(*) FROM conflicts WHERE project_id = ? AND status = 'open'", (project["id"],)
        ).fetchone()[0]
        last = conn.execute(
            "SELECT MAX(updated_at) FROM memories WHERE project_id = ?", (project["id"],)
        ).fetchone()[0]
        data = dict(project)
        data["memory_count"] = total
        data["layers"] = layers
        data["open_conflicts"] = open_conflicts
        data["last_activity"] = last or project["updated_at"]
        out.append(data)
    return out


def create_project(conn: sqlite3.Connection, actor: Actor, payload: dict) -> dict:
    name = str(payload.get("name") or "").strip()
    if not name:
        raise MemoryError("Project name is required.")
    slug = str(payload.get("slug") or name).strip().lower()
    slug = "".join(ch if ch.isalnum() else "-" for ch in slug)
    slug = "-".join(filter(None, slug.split("-")))[:48] or f"project-{uuid.uuid4().hex[:6]}"
    if conn.execute("SELECT 1 FROM projects WHERE name = ? OR slug = ?", (name, slug)).fetchone():
        raise MemoryError("A project with that name already exists.", 409)
    now = utcnow()
    project_id = f"prj_{uuid.uuid4().hex[:10]}"
    accent = payload.get("accent") or secrets.choice(
        ["#5eead4", "#a78bfa", "#f0b45f", "#6ea8fe", "#f472b6", "#4ade80"]
    )
    conn.execute(
        "INSERT INTO projects(id, name, slug, description, status, accent, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            project_id,
            name,
            slug,
            str(payload.get("description") or "")[:500],
            payload.get("status") or "active",
            accent,
            now,
            now,
        ),
    )
    activity.log(conn, actor, "project.create", project_id=project_id, detail=f"Created project {name}")
    conn.commit()
    return dict(conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone())


def update_project(conn: sqlite3.Connection, actor: Actor, project_id: str, patch: dict) -> dict:
    row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if not row:
        raise MemoryError("Project not found.", 404)
    fields = {k: v for k, v in patch.items() if k in {"name", "description", "status", "accent"}}
    if not fields:
        return dict(row)
    assignments = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(
        f"UPDATE projects SET {assignments}, updated_at = ? WHERE id = ?",
        [*fields.values(), utcnow(), project_id],
    )
    activity.log(conn, actor, "project.update", project_id=project_id,
                 detail=f"Updated {', '.join(sorted(fields))}")
    conn.commit()
    return dict(conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone())


def stats(conn: sqlite3.Connection) -> dict:
    def scalar(sql: str, params: tuple = ()) -> int:
        return int(conn.execute(sql, params).fetchone()[0] or 0)

    by_layer = {
        row["layer"]: row["n"]
        for row in conn.execute(
            "SELECT layer, COUNT(*) AS n FROM memories WHERE status != 'archived' GROUP BY layer"
        ).fetchall()
    }
    by_status = {
        row["status"]: row["n"]
        for row in conn.execute("SELECT status, COUNT(*) AS n FROM memories GROUP BY status").fetchall()
    }
    by_kind = {
        row["kind"]: row["n"]
        for row in conn.execute(
            "SELECT kind, COUNT(*) AS n FROM memories WHERE status = 'active' GROUP BY kind ORDER BY n DESC LIMIT 8"
        ).fetchall()
    }
    total = sum(by_layer.values())
    now = datetime.now(timezone.utc)
    cutoff_24h = (now - timedelta(hours=24)).isoformat(timespec="seconds")
    cutoff_7d = (now - timedelta(days=7)).isoformat(timespec="seconds")

    timeline = []
    for offset in range(13, -1, -1):
        day = (now - timedelta(days=offset)).date().isoformat()
        count = conn.execute(
            "SELECT COUNT(*) FROM memories WHERE substr(created_at, 1, 10) = ?", (day,)
        ).fetchone()[0]
        timeline.append({"date": day, "count": count})

    avg_conf = conn.execute(
        "SELECT AVG(confidence) FROM memories WHERE status = 'active'"
    ).fetchone()[0] or 0.0

    unverified = scalar(
        "SELECT COUNT(*) FROM memories WHERE status = 'active' AND (last_verified_at IS NULL)"
    )
    stale_cutoff = (now - timedelta(days=30)).isoformat(timespec="seconds")
    stale = scalar(
        "SELECT COUNT(*) FROM memories WHERE status = 'active' AND updated_at < ?", (stale_cutoff,)
    )

    db_bytes = 0
    for suffix in ("", "-wal", "-shm"):
        path = Path(str(config.DB_PATH) + suffix)
        if path.exists():
            db_bytes += path.stat().st_size

    return {
        "memories": total,
        "memories_total_including_archived": scalar("SELECT COUNT(*) FROM memories"),
        "by_layer": {layer: by_layer.get(layer, 0) for layer in config.LAYERS},
        "by_status": by_status,
        "by_kind": by_kind,
        "projects": scalar("SELECT COUNT(*) FROM projects"),
        "active_projects": scalar("SELECT COUNT(*) FROM projects WHERE status = 'active'"),
        "connections": scalar("SELECT COUNT(*) FROM connections WHERE status = 'active'"),
        "open_conflicts": scalar("SELECT COUNT(*) FROM conflicts WHERE status = 'open'"),
        "resolved_conflicts": scalar("SELECT COUNT(*) FROM conflicts WHERE status = 'resolved'"),
        "activity_24h": scalar("SELECT COUNT(*) FROM activity WHERE ts >= ?", (cutoff_24h,)),
        "writes_24h": scalar(
            "SELECT COUNT(*) FROM activity WHERE ts >= ? AND action IN ('create','update','delete','archive','verify')",
            (cutoff_24h,),
        ),
        "new_7d": scalar("SELECT COUNT(*) FROM memories WHERE created_at >= ?", (cutoff_7d,)),
        "avg_confidence": round(float(avg_conf), 3),
        "unverified": unverified,
        "stale": stale,
        "storage_bytes": db_bytes,
        "vector_dim": config.EMBEDDING_DIM if config.EMBEDDING_PROVIDER == "hash" else None,
        "embedding_provider": config.EMBEDDING_PROVIDER,
        "timeline": timeline,
        "top_tags": [
            {"tag": row["tag"], "count": row["n"]}
            for row in conn.execute(
                "SELECT j.value AS tag, COUNT(*) AS n FROM memories m, json_each(m.tags) j "
                "WHERE m.status = 'active' GROUP BY j.value ORDER BY n DESC LIMIT 12"
            ).fetchall()
        ],
    }


def graph_data(conn: sqlite3.Connection, *, project_id: str | None = None, limit: int = 400) -> dict:
    clause = "WHERE status != 'archived'"
    params: list = []
    if project_id:
        clause += " AND project_id = ?"
        params.append(project_id)
    rows = conn.execute(
        f"SELECT id, title, layer, kind, project_id, confidence, status, importance, updated_at "
        f"FROM memories {clause} ORDER BY importance DESC, updated_at DESC LIMIT ?",
        [*params, limit],
    ).fetchall()
    ids = {row["id"] for row in rows}
    nodes = [
        {
            "id": row["id"],
            "label": row["title"],
            "layer": row["layer"],
            "kind": row["kind"],
            "project_id": row["project_id"],
            "confidence": row["confidence"],
            "status": row["status"],
            "importance": row["importance"],
            "updated_at": row["updated_at"],
        }
        for row in rows
    ]
    links = []
    if ids:
        placeholders = ",".join("?" * len(ids))
        for row in conn.execute(
            f"SELECT * FROM memory_links WHERE from_id IN ({placeholders}) AND to_id IN ({placeholders})",
            [*ids, *ids],
        ).fetchall():
            links.append(
                {"source": row["from_id"], "target": row["to_id"], "relation": row["relation"], "weight": row["weight"]}
            )
        for row in conn.execute(
            f"SELECT memory_a, memory_b, severity FROM conflicts WHERE status = 'open' "
            f"AND memory_a IN ({placeholders}) AND memory_b IN ({placeholders})",
            [*ids, *ids],
        ).fetchall():
            links.append(
                {"source": row["memory_a"], "target": row["memory_b"], "relation": "contradicts", "weight": row["severity"]}
            )
    for node in nodes:
        node["degree"] = sum(1 for link in links if link["source"] == node["id"] or link["target"] == node["id"])
    return {"nodes": nodes, "links": links}


def list_connections(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM connections ORDER BY created_at DESC").fetchall()
    out = []
    for row in rows:
        data = dict(row)
        data.pop("key_hash", None)
        data["scopes"] = json.loads(data["scopes"] or "[]")
        data["project_scope"] = json.loads(data["project_scope"]) if data["project_scope"] else None
        out.append(data)
    return out


def create_connection(conn: sqlite3.Connection, actor: Actor, payload: dict) -> dict:
    name = str(payload.get("name") or "").strip()
    if not name:
        raise MemoryError("Connection name is required.")
    scopes = [s for s in (payload.get("scopes") or ["read"]) if s in {"read", "write", "admin"}]
    if not scopes:
        scopes = ["read"]
    project_scope = payload.get("project_scope") or None
    if project_scope is not None:
        project_scope = [p for p in project_scope if p]

    secret = secrets.token_urlsafe(24)
    key = f"abc_{secrets.token_hex(5)}_{secret}"
    from .auth import hash_key

    now = utcnow()
    conn_id = f"con_{uuid.uuid4().hex[:10]}"
    conn.execute(
        "INSERT INTO connections(id, name, provider, model, description, key_prefix, key_hash, scopes, "
        "project_scope, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)",
        (
            conn_id,
            name,
            str(payload.get("provider") or "custom").lower()[:32],
            str(payload.get("model") or "")[:64],
            str(payload.get("description") or "")[:300],
            key[:14],
            hash_key(key),
            json.dumps(scopes),
            json.dumps(project_scope) if project_scope else None,
            now,
        ),
    )
    activity.log(conn, actor, "connection.create", detail=f"Connected {name} ({', '.join(scopes)})")
    conn.commit()
    return {
        "connection": next(c for c in list_connections(conn) if c["id"] == conn_id),
        "api_key": key,
        "notice": "Store this key now — it is shown only once.",
    }


def revoke_connection(conn: sqlite3.Connection, actor: Actor, conn_id: str) -> dict:
    row = conn.execute("SELECT * FROM connections WHERE id = ?", (conn_id,)).fetchone()
    if not row:
        raise MemoryError("Connection not found.", 404)
    conn.execute("UPDATE connections SET status = 'revoked' WHERE id = ?", (conn_id,))
    activity.log(conn, actor, "connection.revoke", detail=f"Revoked {row['name']}")
    conn.commit()
    return {"revoked": True, "id": conn_id}


def rotate_connection_key(conn: sqlite3.Connection, actor: Actor, conn_id: str) -> dict:
    row = conn.execute("SELECT * FROM connections WHERE id = ?", (conn_id,)).fetchone()
    if not row:
        raise MemoryError("Connection not found.", 404)
    from .auth import hash_key

    secret = secrets.token_urlsafe(24)
    key = f"abc_{secrets.token_hex(5)}_{secret}"
    conn.execute(
        "UPDATE connections SET key_prefix = ?, key_hash = ?, status = 'active' WHERE id = ?",
        (key[:14], hash_key(key), conn_id),
    )
    activity.log(conn, actor, "connection.rotate", detail=f"Rotated key for {row['name']}")
    conn.commit()
    return {"api_key": key, "notice": "Store this key now — it replaces the previous key."}


def dashboard(conn: sqlite3.Connection, actor: Actor) -> dict:
    return {
        "stats": stats(conn),
        "recent_activity": activity.recent(conn, limit=12),
        "recent_memories": list_memories(conn, limit=6, sort="updated")["items"],
        "projects": projects_with_stats(conn),
        "conflicts": conflicts.list_conflicts(conn, limit=5),
        "connections": list_connections(conn),
        "layers": config.LAYERS,
    }


def export_json(conn: sqlite3.Connection) -> dict:
    tables = ["projects", "memories", "memory_versions", "memory_links", "conflicts", "connections", "activity"]
    payload = {"exported_at": utcnow(), "version": config.VERSION, "tables": {}}
    for table in tables:
        rows = [dict(row) for row in conn.execute(f"SELECT * FROM {table}").fetchall()]
        if table == "connections":
            for row in rows:
                row.pop("key_hash", None)
        if table == "memories":
            # Embeddings are derived data: reindex on import instead of shipping blobs.
            for row in rows:
                row.pop("embedding", None)
        payload["tables"][table] = rows
    return payload


def backup_sqlite(conn: sqlite3.Connection) -> dict:
    config.ensure_dirs()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    target = config.BACKUP_DIR / f"ai_brain_core-{stamp}.db"
    dest = sqlite3.connect(str(target))
    try:
        conn.backup(dest)
    finally:
        dest.close()
    return {"path": str(target), "bytes": target.stat().st_size, "created_at": utcnow()}


def reindex(conn: sqlite3.Connection) -> dict:
    rows = conn.execute("SELECT * FROM memories").fetchall()
    count = 0
    for row in rows:
        tags = json.loads(row["tags"] or "[]")
        blob, model = _embedding_for(row["title"], row["content"], row["summary"], tags)
        conn.execute("UPDATE memories SET embedding = ?, embedding_model = ? WHERE id = ?", (blob, model, row["id"]))
        count += 1
    conn.execute("INSERT INTO memory_fts(memory_fts) VALUES('rebuild')")
    conn.commit()
    return {"reindexed": count, "provider": config.EMBEDDING_PROVIDER, "model": config.EMBEDDING_MODEL}
