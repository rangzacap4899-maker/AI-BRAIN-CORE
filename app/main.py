"""FastAPI application: REST API, MCP endpoint and the console UI."""

from __future__ import annotations

import contextlib
import secrets
import sqlite3
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import activity, auth, config, conflicts, db, mcp, memory_service, seed
from .auth import Actor, ensure_project_access, get_actor, require_admin, require_scope
from .db import get_db
from .schemas import (
    ConflictResolve,
    ConnectionCreate,
    LinkCreate,
    MemoryCreate,
    MemoryPatch,
    ProjectCreate,
    ProjectPatch,
)

LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def bootstrap(conn: sqlite3.Connection) -> str:
    token = db.get_setting(conn, "admin_token")
    if not token:
        token = secrets.token_urlsafe(32)
        db.set_setting(conn, "admin_token", token)
    db.set_setting(conn, "app_version", config.VERSION)
    conn.commit()

    token_file = config.DATA_DIR / "console-token.txt"
    token_file.parent.mkdir(parents=True, exist_ok=True)
    try:
        if not token_file.exists() or token_file.read_text(encoding="utf-8").strip() != token:
            token_file.write_text(token, encoding="utf-8")
    except OSError:
        pass

    if config.SEED_DEMO:
        seeded = seed.seed(conn)
        if seeded:
            print("[AI BRAIN CORE] seeded demo memory fabric", flush=True)
    return token


def create_app() -> FastAPI:
    config.ensure_dirs()

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        conn = db.init_db()
        app.state.admin_token = bootstrap(conn)
        conn.close()
        print(f"[AI BRAIN CORE] ready · db={config.DB_PATH}", flush=True)
        yield

    app = FastAPI(
        title="AI BRAIN CORE",
        description="Unified, provider-agnostic memory engine for AI assistants.",
        version=config.VERSION,
        lifespan=lifespan,
    )

    @app.exception_handler(memory_service.MemoryError)
    async def _memory_error(request: Request, exc: memory_service.MemoryError):
        return JSONResponse({"detail": exc.message}, status_code=exc.status_code)

    @app.middleware("http")
    async def _headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path.startswith("/api/") or request.url.path == "/":
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.get("/healthz", include_in_schema=False)
    def healthz():
        conn = db.connect()
        try:
            count = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
        finally:
            conn.close()
        return {"status": "ok", "app": config.APP_NAME, "version": config.VERSION, "memories": count}

    @app.get("/", include_in_schema=False)
    def index(request: Request, conn: sqlite3.Connection = Depends(get_db)):
        html_path = config.WEB_DIR / "index.html"
        if not html_path.exists():
            raise HTTPException(status_code=500, detail="Console UI is missing (web/index.html).")
        response = HTMLResponse(html_path.read_text(encoding="utf-8"))
        host = request.client.host if request.client else ""
        token = db.get_setting(conn, "admin_token")
        if host in LOOPBACK and token:
            response.set_cookie(
                auth.COOKIE_NAME,
                token,
                httponly=True,
                samesite="lax",
                max_age=60 * 60 * 24 * 30,
            )
        return response

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon():
        path = config.WEB_DIR / "favicon.svg"
        if path.exists():
            return FileResponse(path, media_type="image/svg+xml")
        raise HTTPException(status_code=404)

    # ------------------------------------------------------------------ session
    @app.get("/api/session")
    def session(actor: Actor = Depends(get_actor), conn: sqlite3.Connection = Depends(get_db)):
        projects = memory_service.projects_with_stats(conn, actor.project_ids)
        return {
            "actor": {
                "id": actor.id,
                "name": actor.name,
                "kind": actor.kind,
                "scopes": sorted(actor.scopes),
                "project_ids": sorted(actor.project_ids) if actor.project_ids else None,
                "channel": actor.channel,
            },
            "app": {"name": config.APP_NAME, "tagline": config.APP_TAGLINE, "version": config.VERSION},
            "layers": config.LAYERS,
            "kinds": config.KINDS,
            "providers": ["chatgpt", "claude", "ollama", "agent", "custom"],
            "embedding": {
                "provider": config.EMBEDDING_PROVIDER,
                "model": config.EMBEDDING_MODEL,
                "dim": config.EMBEDDING_DIM if config.EMBEDDING_PROVIDER == "hash" else None,
            },
            "projects": projects,
            "endpoints": {"rest": "/api", "mcp": "/mcp", "docs": "/docs"},
        }

    # ---------------------------------------------------------------- dashboard
    @app.get("/api/dashboard")
    def dashboard(actor: Actor = Depends(require_scope("read")), conn: sqlite3.Connection = Depends(get_db)):
        data = memory_service.dashboard(conn, actor)
        if actor.project_ids is not None:
            data["projects"] = [p for p in data["projects"] if p["id"] in actor.project_ids]
        return data

    @app.get("/api/stats")
    def stats(actor: Actor = Depends(require_scope("read")), conn: sqlite3.Connection = Depends(get_db)):
        return memory_service.stats(conn)

    # ----------------------------------------------------------------- memories
    @app.get("/api/memories")
    def list_memories(
        project: str | None = None,
        layer: str | None = None,
        kind: str | None = None,
        status: str | None = "active",
        tag: str | None = None,
        q: str | None = None,
        sort: str = "updated",
        limit: int = Query(50, ge=1, le=200),
        offset: int = Query(0, ge=0),
        actor: Actor = Depends(require_scope("read")),
        conn: sqlite3.Connection = Depends(get_db),
    ):
        ensure_project_access(actor, project)
        return memory_service.list_memories(
            conn,
            project_id=project,
            layer=layer,
            kind=kind,
            status=status,
            tag=tag,
            q=q,
            sort=sort,
            limit=limit,
            offset=offset,
            allowed_projects=actor.project_ids,
        )

    @app.post("/api/memories", status_code=201)
    def create_memory(
        payload: MemoryCreate,
        actor: Actor = Depends(require_scope("write")),
        conn: sqlite3.Connection = Depends(get_db),
    ):
        result = memory_service.create_memory(conn, actor, payload.model_dump(exclude_none=True))
        if result["duplicate"]:
            return JSONResponse(result, status_code=200)
        return result

    @app.get("/api/memories/{memory_id}")
    def read_memory(
        memory_id: str,
        actor: Actor = Depends(require_scope("read")),
        conn: sqlite3.Connection = Depends(get_db),
    ):
        return memory_service.get_memory(conn, memory_id, actor)

    @app.patch("/api/memories/{memory_id}")
    def patch_memory(
        memory_id: str,
        payload: MemoryPatch,
        actor: Actor = Depends(require_scope("write")),
        conn: sqlite3.Connection = Depends(get_db),
    ):
        data = payload.model_dump(exclude_none=True)
        change_note = data.pop("change_note", "")
        return memory_service.update_memory(conn, actor, memory_id, data, change_note=change_note)

    @app.delete("/api/memories/{memory_id}")
    def remove_memory(
        memory_id: str,
        hard: bool = False,
        actor: Actor = Depends(require_scope("write")),
        conn: sqlite3.Connection = Depends(get_db),
    ):
        if hard and not actor.is_admin:
            raise HTTPException(status_code=403, detail="Hard delete requires administrator scope.")
        return memory_service.delete_memory(conn, actor, memory_id, hard=hard)

    @app.post("/api/memories/{memory_id}/verify")
    def verify_memory(
        memory_id: str,
        actor: Actor = Depends(require_scope("write")),
        conn: sqlite3.Connection = Depends(get_db),
    ):
        return memory_service.verify_memory(conn, actor, memory_id)

    @app.post("/api/memories/{memory_id}/links", status_code=201)
    def link_memory(
        memory_id: str,
        payload: LinkCreate,
        actor: Actor = Depends(require_scope("write")),
        conn: sqlite3.Connection = Depends(get_db),
    ):
        source = conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
        target = conn.execute("SELECT * FROM memories WHERE id = ?", (payload.to_id,)).fetchone()
        if not source or not target:
            raise HTTPException(status_code=404, detail="Memory not found.")
        ensure_project_access(actor, source["project_id"])
        if payload.relation not in {"related", "supports", "contradicts", "supersedes", "derived_from"}:
            raise HTTPException(status_code=400, detail="Unsupported relation.")
        import uuid

        conn.execute(
            "INSERT OR IGNORE INTO memory_links(id, from_id, to_id, relation, weight, created_at) "
            "VALUES (?, ?, ?, ?, 1.0, ?)",
            (f"lnk_{uuid.uuid4().hex[:10]}", memory_id, payload.to_id, payload.relation, db.utcnow()),
        )
        activity.log(conn, actor, "link", memory_id=memory_id, project_id=source["project_id"],
                     detail=f"{payload.relation} → {target['title']}", commit=True)
        return {"linked": True, "from": memory_id, "to": payload.to_id, "relation": payload.relation}

    @app.get("/api/search")
    def search_memories(
        q: str = Query(..., min_length=1),
        project: str | None = None,
        layer: str | None = None,
        kind: str | None = None,
        mode: str = "hybrid",
        limit: int = Query(25, ge=1, le=100),
        actor: Actor = Depends(require_scope("read")),
        conn: sqlite3.Connection = Depends(get_db),
    ):
        ensure_project_access(actor, project)
        if mode not in {"hybrid", "keyword", "vector"}:
            raise HTTPException(status_code=400, detail="mode must be hybrid, keyword or vector")
        return memory_service.search_memories(
            conn, actor, q, project_id=project, layer=layer, kind=kind, limit=limit, mode=mode,
            allowed_projects=actor.project_ids,
        )

    # ----------------------------------------------------------------- projects
    @app.get("/api/projects")
    def list_projects(
        actor: Actor = Depends(require_scope("read")), conn: sqlite3.Connection = Depends(get_db)
    ):
        return {"items": memory_service.projects_with_stats(conn, actor.project_ids)}

    @app.post("/api/projects", status_code=201)
    def create_project(
        payload: ProjectCreate,
        actor: Actor = Depends(require_scope("write")),
        conn: sqlite3.Connection = Depends(get_db),
    ):
        return memory_service.create_project(conn, actor, payload.model_dump(exclude_none=True))

    @app.patch("/api/projects/{project_id}")
    def patch_project(
        project_id: str,
        payload: ProjectPatch,
        actor: Actor = Depends(require_scope("write")),
        conn: sqlite3.Connection = Depends(get_db),
    ):
        ensure_project_access(actor, project_id)
        return memory_service.update_project(conn, actor, project_id, payload.model_dump(exclude_none=True))

    # -------------------------------------------------------------- connections
    @app.get("/api/connections")
    def list_connections(actor: Actor = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db)):
        return {"items": memory_service.list_connections(conn)}

    @app.post("/api/connections", status_code=201)
    def create_connection(
        payload: ConnectionCreate,
        actor: Actor = Depends(require_admin),
        conn: sqlite3.Connection = Depends(get_db),
    ):
        return memory_service.create_connection(conn, actor, payload.model_dump(exclude_none=True))

    @app.post("/api/connections/{connection_id}/revoke")
    def revoke_connection(
        connection_id: str,
        actor: Actor = Depends(require_admin),
        conn: sqlite3.Connection = Depends(get_db),
    ):
        return memory_service.revoke_connection(conn, actor, connection_id)

    @app.post("/api/connections/{connection_id}/rotate")
    def rotate_connection(
        connection_id: str,
        actor: Actor = Depends(require_admin),
        conn: sqlite3.Connection = Depends(get_db),
    ):
        return memory_service.rotate_connection_key(conn, actor, connection_id)

    # ---------------------------------------------------------------- conflicts
    @app.get("/api/conflicts")
    def list_conflicts(
        status: str = "open",
        project: str | None = None,
        actor: Actor = Depends(require_scope("read")),
        conn: sqlite3.Connection = Depends(get_db),
    ):
        ensure_project_access(actor, project)
        return {"items": conflicts.list_conflicts(conn, status=status, project_id=project)}

    @app.post("/api/conflicts/{conflict_id}/resolve")
    def resolve_conflict(
        conflict_id: str,
        payload: ConflictResolve,
        actor: Actor = Depends(require_scope("write")),
        conn: sqlite3.Connection = Depends(get_db),
    ):
        row = conflicts.resolve(
            conn, conflict_id, payload.resolution, resolved_by=actor.name, note=payload.note
        )
        if not row:
            raise HTTPException(status_code=404, detail="Conflict not found.")
        activity.log(conn, actor, "conflict.resolve", detail=f"{conflict_id}: {payload.resolution}", commit=True)
        return row

    # ----------------------------------------------------------------- activity
    @app.get("/api/activity")
    def list_activity(
        limit: int = Query(60, ge=1, le=300),
        project: str | None = None,
        actor: Actor = Depends(require_scope("read")),
        conn: sqlite3.Connection = Depends(get_db),
    ):
        ensure_project_access(actor, project)
        return {"items": activity.recent(conn, limit=limit, project_id=project)}

    # -------------------------------------------------------------------- graph
    @app.get("/api/graph")
    def graph(
        project: str | None = None,
        limit: int = Query(400, ge=20, le=1500),
        actor: Actor = Depends(require_scope("read")),
        conn: sqlite3.Connection = Depends(get_db),
    ):
        ensure_project_access(actor, project)
        data = memory_service.graph_data(conn, project_id=project, limit=limit)
        if actor.project_ids is not None:
            allowed = actor.project_ids
            data["nodes"] = [n for n in data["nodes"] if n["project_id"] in allowed]
            keep = {n["id"] for n in data["nodes"]}
            data["links"] = [l for l in data["links"] if l["source"] in keep and l["target"] in keep]
        return data

    # ------------------------------------------------------------------- admin
    @app.post("/api/admin/reindex")
    def reindex(actor: Actor = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db)):
        result = memory_service.reindex(conn)
        activity.log(conn, actor, "admin.reindex", detail=f"Reindexed {result['reindexed']} memories", commit=True)
        return result

    @app.get("/api/backup/sqlite")
    def backup(actor: Actor = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db)):
        info = memory_service.backup_sqlite(conn)
        activity.log(conn, actor, "admin.backup", detail=f"Backup → {Path(info['path']).name}", commit=True)
        return info

    @app.get("/api/export")
    def export(actor: Actor = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db)):
        payload = memory_service.export_json(conn)
        response = JSONResponse(payload)
        response.headers["Content-Disposition"] = 'attachment; filename="ai-brain-core-export.json"'
        return response

    # --------------------------------------------------------------------- MCP
    app.post("/mcp")(mcp.mcp_endpoint)

    @app.get("/mcp", include_in_schema=False)
    def mcp_info(actor: Actor = Depends(get_actor)):
        return {
            "name": "ai-brain-core",
            "protocol": mcp.PROTOCOL_VERSION,
            "transport": "http-jsonrpc",
            "tools": [tool["name"] for tool in mcp.TOOLS],
            "hint": "POST JSON-RPC 2.0 here with Authorization: Bearer <api-key>.",
        }

    static_dir = config.WEB_DIR
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str):
        if full_path.startswith(("api/", "mcp", "docs", "openapi.json")):
            raise HTTPException(status_code=404, detail="Not found")
        path = config.WEB_DIR / full_path
        if path.is_file():
            return FileResponse(path)
        raise HTTPException(status_code=404, detail="Not found")

    return app


app = create_app()
