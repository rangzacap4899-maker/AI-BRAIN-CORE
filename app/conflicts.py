"""Contradiction detection for the memory fabric.

Memory is only useful if it can be trusted. Every write is compared against the
nearest existing memories; when two statements look like they describe the same
thing but disagree, a review item lands in the conflict inbox instead of being
silently overwritten.

Three independent signals are combined, because a single similarity number is
too weak for short Thai notes:

* semantic distance (cosine of the stored embedding)
* lexical topic overlap (Latin words + Thai trigrams)
* metadata overlap (shared tags, same page of numbers, polarity/negation)
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid

import numpy as np

from . import embeddings
from .db import utcnow

NEGATIONS = (
    "ไม่",
    "ไม่ใช่",
    "ไม่ต้อง",
    "ยกเลิก",
    "เลิกใช้",
    "ห้าม",
    "ล้าสมัย",
    "ผิด",
    "no longer",
    "not ",
    "don't",
    "dont",
    "deprecated",
    "instead of",
    "superseded",
)

NUMBER_RE = re.compile(r"(?<![\w.])\d+(?:,\d{3})*(?![\w.])")
TOKEN_RE = re.compile(r"[a-z0-9_+#\-]{2,}|[\u0E00-\u0E7F]{2,}")

MAX_CONFLICTS_PER_WRITE = 2


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def has_negation(text: str) -> bool:
    low = _norm(text)
    return any(neg in low for neg in NEGATIONS)


def numbers(text: str) -> set[str]:
    return {match.replace(",", "") for match in NUMBER_RE.findall(text or "")}


def latin_tokens(text: str) -> set[str]:
    return {tok.lower() for tok in TOKEN_RE.findall(_norm(text)) if tok.isascii() and len(tok) >= 3}


def _thai_ngrams(run: str) -> set[str]:
    n = 3 if len(run) >= 3 else len(run)
    return {run[i : i + n] for i in range(len(run) - n + 1)} if n else {run}


def title_tokens(title: str) -> set[str]:
    tokens: set[str] = set()
    for tok in TOKEN_RE.findall(_norm(title)):
        if tok.isascii() or len(tok) > 6:
            tokens.add(tok)
        else:
            tokens |= _thai_ngrams(tok)
    return tokens


def topic_tokens(text: str) -> set[str]:
    tokens: set[str] = set()
    for tok in TOKEN_RE.findall(_norm(text)):
        if tok.isascii():
            if len(tok) >= 3:
                tokens.add(tok)
        else:
            tokens |= _thai_ngrams(tok)
    return tokens


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _pair_key(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a < b else (b, a)


def _record(
    conn: sqlite3.Connection,
    *,
    project_id: str | None,
    a: str,
    b: str,
    reason: str,
    detail: str,
    severity: float,
) -> dict | None:
    a, b = _pair_key(a, b)
    existing = conn.execute(
        "SELECT * FROM conflicts WHERE memory_a = ? AND memory_b = ? AND reason = ? AND status = 'open'",
        (a, b, reason),
    ).fetchone()
    if existing:
        return None
    cid = f"cnf_{uuid.uuid4().hex[:10]}"
    conn.execute(
        "INSERT OR IGNORE INTO conflicts(id, project_id, memory_a, memory_b, reason, detail, severity, status, detected_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?)",
        (cid, project_id, a, b, reason, detail[:400], severity, utcnow()),
    )
    return {
        "id": cid,
        "project_id": project_id,
        "memory_a": a,
        "memory_b": b,
        "reason": reason,
        "detail": detail[:400],
        "severity": severity,
    }


def detect(conn: sqlite3.Connection, memory: sqlite3.Row | dict, limit_neighbors: int = 12) -> list[dict]:
    """Compare one memory against nearby memories and record contradictions."""
    mem = dict(memory)
    if mem.get("status") in {"archived", "superseded"} or not mem.get("embedding"):
        return []

    rows = conn.execute(
        "SELECT * FROM memories WHERE id != ? AND status = 'active' AND embedding IS NOT NULL "
        "AND (project_id IS ? OR project_id = ?)",
        (mem["id"], mem.get("project_id"), mem.get("project_id")),
    ).fetchall()

    base = embeddings.from_blob(mem["embedding"])
    scored: list[tuple[float, sqlite3.Row]] = []
    for row in rows:
        vec = embeddings.from_blob(row["embedding"])
        if vec.shape == base.shape:
            scored.append((float(np.dot(base, vec)), row))
    scored.sort(key=lambda item: item[0], reverse=True)

    my_tags = set(json.loads(mem.get("tags") or "[]"))
    my_title = title_tokens(mem["title"])
    my_topic = topic_tokens(f"{mem['title']} {mem['content']}")
    my_numbers = numbers(mem["content"])
    my_title_numbers = numbers(mem["title"])
    my_latin = latin_tokens(f"{mem['title']} {mem['content']}")
    title_latin = latin_tokens(mem["title"])
    my_title_neg = has_negation(mem["title"])

    found: list[tuple[float, dict]] = []
    for similarity, other in scored[: max(limit_neighbors, 0)]:
        other_tags = set(json.loads(other["tags"] or "[]"))
        shared_tag = bool(my_tags & other_tags)
        title_sim = jaccard(my_title, title_tokens(other["title"]))
        topic_sim = jaccard(my_topic, topic_tokens(f"{other['title']} {other['content']}"))
        neg_flip = my_title_neg != has_negation(other["title"])
        other_latin = latin_tokens(f"{other['title']} {other['content']}")
        shared_latin = my_latin & other_latin
        shared_title_latin = title_latin & latin_tokens(other["title"])
        title_numeric_clash = bool(
            my_title_numbers
            and numbers(other["title"])
            and my_title_numbers != numbers(other["title"])
        )

        reason = None
        severity = 0.0
        detail = ""

        if neg_flip and (
            shared_title_latin or title_sim >= 0.35 or (shared_tag and title_sim >= 0.25 and similarity >= 0.2)
        ):
            reason = "negation"
            severity = 0.85
            detail = (
                "Statements cover the same topic but one negates the other "
                f"(shared terms: {', '.join(sorted(shared_title_latin)) or 'context'}; "
                f"similarity {similarity:.0%})."
            )
        elif title_numeric_clash and (shared_tag or title_sim >= 0.25 or topic_sim >= 0.2):
            other_title_numbers = numbers(other["title"])
            reason = "numeric-drift"
            severity = 0.72
            detail = (
                f"Values disagree: {', '.join(sorted(my_title_numbers))} vs "
                f"{', '.join(sorted(other_title_numbers))} in '{other['title']}'."
            )
        elif title_sim >= 0.75 and _norm(mem["content"])[:120] != _norm(other["content"])[:120]:
            reason = "duplicate-title"
            severity = 0.58
            detail = f"Two memories share a title but disagree on the details ({similarity:.0%} similarity)."
        elif similarity >= 0.5:
            reason = "near-duplicate"
            severity = 0.4
            detail = "Two memories describe almost the same thing; consider merging."

        if reason and severity >= 0.4:
            payload = _record(
                conn,
                project_id=mem.get("project_id"),
                a=mem["id"],
                b=other["id"],
                reason=reason,
                detail=detail,
                severity=severity,
            )
            if payload:
                payload.update(
                    other_title=other["title"],
                    similarity=round(similarity, 3),
                    topic_overlap=round(topic_sim, 3),
                )
                found.append((severity, payload))

    found.sort(key=lambda item: item[0], reverse=True)
    return [payload for _, payload in found[:MAX_CONFLICTS_PER_WRITE]]


def list_conflicts(conn: sqlite3.Connection, status: str = "open", project_id: str | None = None, limit: int = 50) -> list[dict]:
    sql = (
        "SELECT c.*, a.title AS a_title, a.layer AS a_layer, a.content AS a_content, a.updated_at AS a_updated, "
        "b.title AS b_title, b.layer AS b_layer, b.content AS b_content, b.updated_at AS b_updated, "
        "p.name AS project_name "
        "FROM conflicts c "
        "JOIN memories a ON a.id = c.memory_a "
        "JOIN memories b ON b.id = c.memory_b "
        "LEFT JOIN projects p ON p.id = c.project_id "
        "WHERE c.status = ?"
    )
    params: list = [status]
    if project_id:
        sql += " AND c.project_id = ?"
        params.append(project_id)
    sql += " ORDER BY c.severity DESC, c.detected_at DESC LIMIT ?"
    params.append(limit)
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def resolve(
    conn: sqlite3.Connection,
    conflict_id: str,
    resolution: str,
    resolved_by: str,
    note: str = "",
) -> dict | None:
    row = conn.execute("SELECT * FROM conflicts WHERE id = ?", (conflict_id,)).fetchone()
    if not row:
        return None
    now = utcnow()
    winner = loser = None
    if resolution == "keep_a":
        winner, loser = row["memory_a"], row["memory_b"]
    elif resolution == "keep_b":
        winner, loser = row["memory_b"], row["memory_a"]

    if loser:
        conn.execute(
            "UPDATE memories SET status = 'superseded', updated_at = ? WHERE id = ?", (now, loser)
        )
        conn.execute(
            "INSERT OR IGNORE INTO memory_links(id, from_id, to_id, relation, weight, created_at) "
            "VALUES (?, ?, ?, 'supersedes', 1.0, ?)",
            (f"lnk_{uuid.uuid4().hex[:10]}", winner, loser, now),
        )
    conn.execute(
        "UPDATE conflicts SET status = 'resolved', resolution = ?, resolved_at = ?, resolved_by = ?, "
        "detail = CASE WHEN ? = '' THEN detail ELSE detail || ' | ' || ? END WHERE id = ?",
        (resolution, now, resolved_by, note, note, conflict_id),
    )
    return dict(conn.execute("SELECT * FROM conflicts WHERE id = ?", (conflict_id,)).fetchone())
