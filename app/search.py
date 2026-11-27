"""Hybrid retrieval: SQLite FTS5 (trigram) + vector cosine, fused with boosts."""

from __future__ import annotations

import json
import re
import sqlite3

import numpy as np

from . import embeddings
from .db import utcnow

FTS_MIN_TOKEN = 3  # trigram tokenizer needs >= 3 characters


def _fts_terms(query: str) -> list[str]:
    tokens = [t for t in re.split(r"\s+", query.strip()) if t]
    return [t for t in tokens if len(t) >= FTS_MIN_TOKEN]


def _fts_query(query: str, operator: str = "AND") -> str:
    usable = _fts_terms(query)
    if not usable:
        return ""
    quoted = ['"' + t.replace('"', '""') + '"' for t in usable]
    return f" {operator} ".join(quoted)


def _row_to_dict(row: sqlite3.Row) -> dict:
    data = dict(row)
    data["tags"] = json.loads(data.get("tags") or "[]")
    data.pop("embedding", None)
    return data


def keyword_search(
    conn: sqlite3.Connection,
    query: str,
    *,
    project_id: str | None = None,
    layer: str | None = None,
    layer_in: list[str] | None = None,
    kind: str | None = None,
    status: str | None = None,
    limit: int = 40,
) -> list[dict]:
    match = _fts_query(query)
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
    if status:
        clauses.append("m.status = ?")
        params.append(status)
    else:
        clauses.append("m.status != 'archived'")
    where = (" AND " + " AND ".join(clauses)) if clauses else ""

    def run(match_sql: str, match_params: list) -> list[sqlite3.Row]:
        sql = (
            "SELECT m.*, bm25(memory_fts) AS fts_rank "
            "FROM memory_fts JOIN memories m ON m.rowid = memory_fts.rowid "
            f"WHERE memory_fts MATCH ?{where} ORDER BY fts_rank ASC LIMIT ?"
        )
        return conn.execute(sql, [*match_params, *params, max(limit, 1)]).fetchall()

    if match:
        rows = run(match, [match])
        if not rows and len(_fts_terms(query)) > 1:
            # Multi-word queries often include a word the memory does not use;
            # fall back to OR so partial matches still surface, ranked by bm25.
            rows = run(_fts_query(query, "OR"), [_fts_query(query, "OR")])
    else:
        # Fallback for very short queries (e.g. "AI"): substring scan.
        sql = (
            "SELECT m.*, 0.0 AS fts_rank FROM memories m "
            f"WHERE lower(m.title || ' ' || m.content || ' ' || m.tags) LIKE ?{where} LIMIT ?"
        )
        rows = conn.execute(sql, [f"%{query.strip().lower()}%", *params, max(limit, 1)]).fetchall()

    out = []
    for row in rows:
        item = _row_to_dict(row)
        item["keyword_score"] = abs(float(item.pop("fts_rank", 0.0)))
        out.append(item)
    return out


def vector_search(
    conn: sqlite3.Connection,
    query: str,
    *,
    project_id: str | None = None,
    layer: str | None = None,
    layer_in: list[str] | None = None,
    kind: str | None = None,
    status: str | None = None,
    limit: int = 40,
) -> list[dict]:
    qvec, _ = embeddings.embed_text(query)
    clauses = ["embedding IS NOT NULL"]
    params: list = []
    if project_id:
        clauses.append("project_id = ?")
        params.append(project_id)
    if layer:
        clauses.append("layer = ?")
        params.append(layer)
    if layer_in:
        clauses.append(f"layer IN ({','.join('?' * len(layer_in))})")
        params.extend(layer_in)
    if kind:
        clauses.append("kind = ?")
        params.append(kind)
    clauses.append("status = ?" if status else "status != 'archived'")
    if status:
        params.append(status)

    rows = conn.execute(
        f"SELECT * FROM memories WHERE {' AND '.join(clauses)}", params
    ).fetchall()

    scored: list[tuple[float, sqlite3.Row]] = []
    for row in rows:
        vec = embeddings.from_blob(row["embedding"])
        if vec.shape != qvec.shape:
            continue
        scored.append((float(np.dot(qvec, vec)), row))
    scored.sort(key=lambda item: item[0], reverse=True)

    out = []
    for score, row in scored[:limit]:
        if score <= 0.12:
            continue
        item = _row_to_dict(row)
        item["vector_score"] = score
        out.append(item)
    return out


def _recency_boost(updated_at: str) -> float:
    from datetime import datetime

    try:
        then = datetime.fromisoformat(updated_at)
        now = datetime.fromisoformat(utcnow())
        days = max((now - then).total_seconds() / 86400.0, 0.0)
    except ValueError:
        return 0.0
    return max(0.0, 0.12 - min(days, 60) * 0.002)


def hybrid_search(
    conn: sqlite3.Connection,
    query: str,
    *,
    project_id: str | None = None,
    layer: str | None = None,
    layer_in: list[str] | None = None,
    kind: str | None = None,
    status: str | None = None,
    limit: int = 40,
    mode: str = "hybrid",
) -> list[dict]:
    query = (query or "").strip()
    if not query:
        return []

    keyword = keyword_search(
        conn, query, project_id=project_id, layer=layer, layer_in=layer_in,
        kind=kind, status=status, limit=200,
    ) if mode in {"hybrid", "keyword"} else []
    vector = vector_search(
        conn, query, project_id=project_id, layer=layer, layer_in=layer_in,
        kind=kind, status=status, limit=200,
    ) if mode in {"hybrid", "vector"} else []

    merged: dict[str, dict] = {}
    max_kw = max((item["keyword_score"] for item in keyword), default=0.0) or 1.0
    max_vec = max((item["vector_score"] for item in vector), default=0.0) or 1.0

    for item in keyword:
        entry = merged.setdefault(item["id"], {**item, "match": [], "score": 0.0})
        entry["match"].append("keyword")
        entry["score"] += 0.60 * (item["keyword_score"] / max_kw)
    for item in vector:
        entry = merged.setdefault(item["id"], {**item, "match": [], "score": 0.0})
        entry["match"].append("semantic")
        entry["vector_score"] = item["vector_score"]
        entry["score"] += 0.40 * (item["vector_score"] / max_vec)

    results = []
    for item in merged.values():
        item["score"] += _recency_boost(item.get("updated_at", "")) * 0.3
        item["score"] += (item.get("importance", 3) - 3) * 0.004
        if item.get("pinned"):
            item["score"] += 0.01
        results.append(item)

    results.sort(key=lambda i: i["score"], reverse=True)
    results = results[: max(limit, 1)]
    if results:
        top = max(item["score"] for item in results) or 1.0
        for item in results:
            item["score"] = round(min(item["score"] / top, 1.0), 4)
    return results
