"""Append-only activity ledger for every read / write performed through the API."""

from __future__ import annotations

import sqlite3

from .auth import Actor
from .db import utcnow


def log(
    conn: sqlite3.Connection,
    actor: Actor,
    action: str,
    *,
    memory_id: str | None = None,
    project_id: str | None = None,
    detail: str = "",
    channel: str | None = None,
    commit: bool = False,
) -> None:
    conn.execute(
        "INSERT INTO activity(ts, actor, actor_id, action, channel, memory_id, project_id, detail) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            utcnow(),
            actor.name,
            actor.id,
            action,
            channel or actor.channel,
            memory_id,
            project_id,
            detail[:500],
        ),
    )
    if commit:
        conn.commit()


def recent(conn: sqlite3.Connection, limit: int = 50, project_id: str | None = None) -> list[dict]:
    sql = "SELECT * FROM activity"
    params: list = []
    if project_id:
        sql += " WHERE project_id = ?"
        params.append(project_id)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    return [dict(row) for row in conn.execute(sql, params).fetchall()]
