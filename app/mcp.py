"""Minimal MCP (Model Context Protocol) server over HTTP JSON-RPC.

Point any MCP-capable client at ``http://127.0.0.1:8765/mcp`` with an API key.
Supported tools: memory_search, memory_remember, memory_update,
project_context, memory_conflicts.
"""

from __future__ import annotations

import json
import sqlite3

from fastapi import Depends, Request, Response
from fastapi.responses import JSONResponse

from . import config, conflicts, memory_service
from .auth import Actor, get_actor, require_scope
from .db import get_db

PROTOCOL_VERSION = "2025-06-18"

TOOLS = [
    {
        "name": "memory_search",
        "description": "Search the shared AI memory fabric (hybrid keyword + semantic).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Free-text query, Thai or English."},
                "project": {"type": "string", "description": "Project id, slug, or name."},
                "layer": {"type": "string", "description": "semantic | episodic | project | knowledge | working"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 8},
            },
            "required": ["query"],
        },
    },
    {
        "name": "memory_remember",
        "description": "Store a durable memory with provenance. Requires the write scope.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "content": {"type": "string"},
                "project": {"type": "string"},
                "layer": {"type": "string"},
                "kind": {"type": "string"},
                "tags": {"type": "array", "items": {"type": "string"}},
                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                "source_ref": {"type": "string"},
            },
            "required": ["title", "content"],
        },
    },
    {
        "name": "memory_update",
        "description": "Patch an existing memory and record a new version. Requires the write scope.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string"},
                "title": {"type": "string"},
                "content": {"type": "string"},
                "status": {"type": "string"},
                "confidence": {"type": "number"},
                "change_note": {"type": "string"},
            },
            "required": ["id"],
        },
    },
    {
        "name": "project_context",
        "description": "Get the working context for a project: latest status, decisions, facts, and open conflicts.",
        "inputSchema": {
            "type": "object",
            "properties": {"project": {"type": "string"}},
            "required": ["project"],
        },
    },
    {
        "name": "memory_conflicts",
        "description": "List unresolved contradictions between memories.",
        "inputSchema": {
            "type": "object",
            "properties": {"project": {"type": "string"}},
        },
    },
]


def _rpc_error(rpc_id, code: int, message: str, data: dict | None = None) -> JSONResponse:
    error = {"code": code, "message": message}
    if data:
        error["data"] = data
    return JSONResponse({"jsonrpc": "2.0", "id": rpc_id, "error": error})


def _resolve_project(conn: sqlite3.Connection, value: str | None) -> str | None:
    if not value:
        return None
    row = conn.execute(
        "SELECT id FROM projects WHERE id = ? OR lower(slug) = lower(?) OR lower(name) = lower(?)",
        (value, value, value),
    ).fetchone()
    return row["id"] if row else None


def _text(payload) -> dict:
    return {
        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}],
        "isError": False,
    }


def _tool_error(message: str) -> dict:
    return {"content": [{"type": "text", "text": message}], "isError": True}


def _call_tool(conn: sqlite3.Connection, actor: Actor, name: str, args: dict) -> dict:
    if name == "memory_search":
        project_id = _resolve_project(conn, args.get("project"))
        result = memory_service.search_memories(
            conn,
            actor,
            str(args.get("query") or ""),
            project_id=project_id,
            layer=args.get("layer"),
            limit=int(args.get("limit") or 8),
        )
        trimmed = [
            {
                "id": item["id"],
                "title": item["title"],
                "content": item["content"][:1200],
                "layer": item["layer"],
                "kind": item["kind"],
                "confidence": item["confidence"],
                "score": round(item.get("score", 0), 3),
                "source_ref": item.get("source_ref", ""),
                "updated_at": item["updated_at"],
                "project_id": item.get("project_id"),
            }
            for item in result["items"]
        ]
        return _text({"query": result["query"], "count": len(trimmed), "results": trimmed})

    if name == "memory_remember":
        if "write" not in actor.scopes:
            return _tool_error("This API key has read-only scope; memory_remember requires write.")
        result = memory_service.create_memory(
            conn,
            actor,
            {
                "title": args.get("title"),
                "content": args.get("content"),
                "project_id": _resolve_project(conn, args.get("project")),
                "layer": args.get("layer") or "semantic",
                "kind": args.get("kind"),
                "tags": args.get("tags") or [],
                "confidence": args.get("confidence", 0.7),
                "source_ref": args.get("source_ref", ""),
                "source_agent": actor.name,
            },
        )
        return _text(
            {
                "stored": not result["duplicate"],
                "duplicate": result["duplicate"],
                "id": result["memory"]["id"],
                "title": result["memory"]["title"],
                "conflicts_detected": result["conflicts"],
            }
        )

    if name == "memory_update":
        if "write" not in actor.scopes:
            return _tool_error("This API key has read-only scope; memory_update requires write.")
        memory_id = str(args.get("id") or "")
        patch = {k: v for k, v in args.items() if k in {"title", "content", "status", "confidence"}}
        result = memory_service.update_memory(
            conn, actor, memory_id, patch, change_note=args.get("change_note", "")
        )
        return _text({"updated": bool(result["changed"]), "changed": result["changed"], "conflicts": result["conflicts"]})

    if name == "project_context":
        project_id = _resolve_project(conn, args.get("project"))
        if not project_id:
            return _tool_error(f"Project '{args.get('project')}' not found.")
        project = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        status_rows = conn.execute(
            "SELECT title, content, updated_at FROM memories WHERE project_id = ? AND layer = 'episodic' "
            "AND kind = 'status' AND status = 'active' ORDER BY updated_at DESC LIMIT 1",
            (project_id,),
        ).fetchall()
        decisions = conn.execute(
            "SELECT title, content, confidence, updated_at FROM memories WHERE project_id = ? "
            "AND kind = 'decision' AND status = 'active' ORDER BY importance DESC, updated_at DESC LIMIT 8",
            (project_id,),
        ).fetchall()
        facts = conn.execute(
            "SELECT title, content, confidence, source_ref FROM memories WHERE project_id = ? "
            "AND kind IN ('fact','status','plan') AND status = 'active' ORDER BY importance DESC LIMIT 12",
            (project_id,),
        ).fetchall()
        open_conflicts = conflicts.list_conflicts(conn, project_id=project_id, limit=5)
        return _text(
            {
                "project": dict(project),
                "latest_status": dict(status_rows[0]) if status_rows else None,
                "decisions": [dict(r) for r in decisions],
                "facts": [dict(r) for r in facts],
                "open_conflicts": open_conflicts,
            }
        )

    if name == "memory_conflicts":
        project_id = _resolve_project(conn, args.get("project"))
        return _text({"conflicts": conflicts.list_conflicts(conn, project_id=project_id, limit=25)})

    return _tool_error(f"Unknown tool: {name}")


async def mcp_endpoint(
    request: Request,
    conn: sqlite3.Connection = Depends(get_db),
    actor: Actor = Depends(get_actor),
):
    try:
        body = await request.json()
    except json.JSONDecodeError:
        return _rpc_error(None, -32700, "Parse error")

    if not isinstance(body, dict):
        return _rpc_error(None, -32600, "Invalid Request")

    rpc_id = body.get("id")
    method = body.get("method", "")
    params = body.get("params") or {}

    if method.startswith("notifications/"):
        return Response(status_code=202)

    if method == "initialize":
        return JSONResponse(
            {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {
                        "name": "ai-brain-core",
                        "title": config.APP_NAME,
                        "version": config.VERSION,
                    },
                    "instructions": (
                        "Shared long-term memory for AI assistants. Search before working, "
                        "remember durable decisions and progress, verify instead of overwriting."
                    ),
                },
            }
        )

    if method == "ping":
        return JSONResponse({"jsonrpc": "2.0", "id": rpc_id, "result": {}})

    if method == "tools/list":
        return JSONResponse({"jsonrpc": "2.0", "id": rpc_id, "result": {"tools": TOOLS}})

    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        try:
            result = _call_tool(conn, actor, name, args)
        except memory_service.MemoryError as exc:
            return JSONResponse(
                {"jsonrpc": "2.0", "id": rpc_id, "result": _tool_error(exc.message)}
            )
        return JSONResponse({"jsonrpc": "2.0", "id": rpc_id, "result": result})

    return _rpc_error(rpc_id, -32601, f"Method not found: {method}")
