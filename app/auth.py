"""API-key authentication and scope enforcement.

The console UI authenticates with an HttpOnly session cookie that is only issued
to loopback clients. External AIs (ChatGPT, Claude, Ollama, agents) use a
scoped API key created from the AI Connections screen:

    Authorization: Bearer abc_<prefix>_<secret>
    X-API-Key: abc_<prefix>_<secret>
"""

from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
from dataclasses import dataclass, field

from fastapi import Depends, HTTPException, Request, status

from .db import get_setting, get_db, utcnow

COOKIE_NAME = "abc_session"
ALL_SCOPES = {"read", "write", "admin"}


@dataclass
class Actor:
    id: str
    name: str
    kind: str  # "operator" | "connection"
    scopes: set[str] = field(default_factory=set)
    project_ids: set[str] | None = None
    channel: str = "ui"

    @property
    def is_admin(self) -> bool:
        return "admin" in self.scopes

    def can_read_project(self, project_id: str | None) -> bool:
        if self.project_ids is None or project_id is None:
            return True
        return project_id in self.project_ids


def hash_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def _bearer(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return (request.headers.get("x-api-key") or "").strip()


def _connection_actor(conn: sqlite3.Connection, raw_key: str, channel: str) -> Actor | None:
    if not raw_key or len(raw_key) < 20:
        return None
    prefix = raw_key[:14]
    row = conn.execute(
        "SELECT * FROM connections WHERE key_prefix = ? AND status = 'active'", (prefix,)
    ).fetchone()
    if not row:
        return None
    if not hmac.compare_digest(row["key_hash"], hash_key(raw_key)):
        return None
    scopes = set(json.loads(row["scopes"] or "[]"))
    project_ids = None
    if row["project_scope"]:
        try:
            project_ids = set(json.loads(row["project_scope"]))
        except json.JSONDecodeError:
            project_ids = None
    conn.execute(
        "UPDATE connections SET last_seen_at = ?, request_count = request_count + 1 WHERE id = ?",
        (utcnow(), row["id"]),
    )
    conn.commit()
    return Actor(
        id=row["id"],
        name=row["name"],
        kind="connection",
        scopes=scopes & ALL_SCOPES,
        project_ids=project_ids,
        channel=channel,
    )


def get_actor(request: Request, conn: sqlite3.Connection = Depends(get_db)) -> Actor:
    admin_token = get_setting(conn, "admin_token")
    presented = request.cookies.get(COOKIE_NAME)
    if presented and admin_token and hmac.compare_digest(presented, admin_token):
        return Actor(id="operator", name="Operator", kind="operator", scopes=set(ALL_SCOPES), channel="ui")

    raw = _bearer(request)
    if raw:
        if admin_token and hmac.compare_digest(raw, admin_token):
            return Actor(id="operator", name="Operator", kind="operator", scopes=set(ALL_SCOPES), channel="api")
        actor = _connection_actor(conn, raw, channel="mcp" if request.url.path.startswith("/mcp") else "api")
        if actor:
            return actor

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing or invalid credentials. Send Authorization: Bearer <api-key> or open the console UI.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def require_scope(scope: str):
    def dependency(actor: Actor = Depends(get_actor)) -> Actor:
        if scope not in actor.scopes:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"This credential lacks the '{scope}' scope.",
            )
        return actor

    return dependency


def require_admin(actor: Actor = Depends(get_actor)) -> Actor:
    if not actor.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator scope required.",
        )
    return actor


def ensure_project_access(actor: Actor, project_id: str | None) -> None:
    if not actor.can_read_project(project_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This credential is not scoped to that project.",
        )
