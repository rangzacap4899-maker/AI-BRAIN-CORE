"""End-to-end API tests for AI BRAIN CORE."""

from __future__ import annotations

import json


def create_memory(client, headers, project_id, **overrides):
    payload = {
        "title": "Test memory",
        "content": "The sky is blue and the tests are green.",
        "project_id": project_id,
        "layer": "project",
        "kind": "fact",
        "tags": ["testing"],
        "confidence": 0.9,
        "source_ref": "pytest",
    }
    payload.update(overrides)
    return client.post("/api/memories", headers=headers, json=payload)


def test_health_and_auth(client):
    assert client.get("/healthz").status_code == 200
    assert client.get("/api/session").status_code == 401
    assert client.get("/api/memories").status_code == 401
    response = client.get("/api/session", headers={"Authorization": "Bearer not-a-real-key"})
    assert response.status_code == 401


def test_session_shape(client, admin_headers):
    response = client.get("/api/session", headers=admin_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["app"]["name"] == "AI BRAIN CORE"
    assert len(data["layers"]) == 5
    assert data["actor"]["scopes"] == ["admin", "read", "write"]


def test_memory_lifecycle(client, admin_headers, project):
    created = create_memory(
        client,
        admin_headers,
        project["id"],
        title="LIVE ARENA uses Canvas",
        content="The game renders with HTML5 Canvas and JavaScript.",
    )
    assert created.status_code == 201, created.text
    memory = created.json()["memory"]
    memory_id = memory["id"]
    assert memory["layer"] == "project"
    assert memory["confidence"] == 0.9

    fetched = client.get(f"/api/memories/{memory_id}", headers=admin_headers)
    assert fetched.status_code == 200
    detail = fetched.json()
    assert detail["project_name"] == project["name"]
    assert len(detail["versions"]) == 1
    assert detail["access_count"] >= 1

    patched = client.patch(
        f"/api/memories/{memory_id}",
        headers=admin_headers,
        json={"content": "Updated: the game renders with HTML5 Canvas, physics in JavaScript.", "confidence": 0.95},
    )
    assert patched.status_code == 200
    assert "content" in patched.json()["changed"]

    versions = client.get(f"/api/memories/{memory_id}", headers=admin_headers).json()["versions"]
    assert len(versions) == 2

    verified = client.post(f"/api/memories/{memory_id}/verify", headers=admin_headers)
    assert verified.status_code == 200
    assert verified.json()["last_verified_at"]

    archived = client.delete(f"/api/memories/{memory_id}", headers=admin_headers)
    assert archived.status_code == 200
    listed = client.get("/api/memories", headers=admin_headers, params={"status": "archived"})
    assert any(item["id"] == memory_id for item in listed.json()["items"])


def test_duplicate_memories_are_deduplicated(client, admin_headers, project):
    first = create_memory(client, admin_headers, project["id"], title="Dup title", content="Dup content")
    assert first.status_code == 201
    second = create_memory(client, admin_headers, project["id"], title="Dup title", content="Dup content")
    assert second.status_code == 200
    assert second.json()["duplicate"] is True
    assert second.json()["memory"]["id"] == first.json()["memory"]["id"]


def test_hybrid_search(client, admin_headers, project):
    create_memory(
        client,
        admin_headers,
        project["id"],
        title="ระบบควบคุมตัวละคร",
        content="AI ตัวก่อนหน้าทำระบบควบคุมตัวละครเสร็จแล้ว ใช้ input จากคีย์บอร์ด",
        tags=["controls"],
    )
    create_memory(
        client,
        admin_headers,
        project["id"],
        title="ระบบเสียงใช้ Web Audio API",
        content="ยังไม่ได้เริ่มทำระบบเสียง",
        tags=["audio"],
    )

    response = client.get("/api/search", headers=admin_headers, params={"q": "ระบบควบคุมตัวละคร"})
    assert response.status_code == 200
    items = response.json()["items"]
    assert items
    assert "ตัวละคร" in items[0]["title"]
    assert set(items[0]["match"]) & {"keyword", "semantic"}

    semantic = client.get("/api/search", headers=admin_headers, params={"q": "ทดสอบ", "mode": "keyword"})
    assert semantic.status_code == 200


def test_numeric_conflict_and_resolution(client, admin_headers, project):
    fact = create_memory(
        client,
        admin_headers,
        project["id"],
        title="ห้องเล่นสูงสุด 8 คนต่อแมตช์",
        content="เซิร์ฟเวอร์รองรับผู้เล่นสูงสุด 8 คนต่อห้อง",
        tags=["netcode", "limit"],
        confidence=0.95,
    )
    assumption = create_memory(
        client,
        admin_headers,
        project["id"],
        title="สันนิษฐานว่าต้องรองรับ 12 คนในโหมดทัวร์นาเมนต์",
        content="ยังไม่ยืนยัน: อาจต้องเปิดห้อง 12 คนสำหรับทัวร์นาเมนต์",
        layer="project",
        kind="assumption",
        tags=["netcode", "open-question"],
        confidence=0.4,
    )
    assert fact.status_code == 201
    assert assumption.status_code == 201
    assert assumption.json()["conflicts"], "expected a numeric drift conflict"

    conflicts = client.get("/api/conflicts", headers=admin_headers, params={"project": project["id"]}).json()["items"]
    assert conflicts and conflicts[0]["reason"] == "numeric-drift"

    conflict = conflicts[0]
    resolved = client.post(
        f"/api/conflicts/{conflict['id']}/resolve",
        headers=admin_headers,
        json={"resolution": "keep_a", "note": "8 players is the confirmed limit"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"

    remaining = client.get("/api/conflicts", headers=admin_headers, params={"project": project["id"]}).json()["items"]
    assert remaining == []


def test_status_memories_supersede_previous(client, admin_headers, project):
    first = create_memory(
        client,
        admin_headers,
        project["id"],
        title="Status: collision done",
        content="Collision is complete.",
        layer="episodic",
        kind="status",
        tags=["status"],
    )
    second = create_memory(
        client,
        admin_headers,
        project["id"],
        title="Status: controls done",
        content="Character controls are complete.",
        layer="episodic",
        kind="status",
        tags=["status"],
    )
    assert second.status_code == 201
    assert first.json()["memory"]["id"] in second.json()["superseded"]

    old = client.get(f"/api/memories/{first.json()['memory']['id']}", headers=admin_headers).json()
    assert old["status"] == "superseded"


def test_connection_scopes_and_restrictions(client, admin_headers, project):
    response = client.post(
        "/api/connections",
        headers=admin_headers,
        json={"name": "Read-only test", "provider": "claude", "scopes": ["read"], "project_scope": [project["id"]]},
    )
    assert response.status_code == 201, response.text
    created = response.json()
    api_key = created["api_key"]
    assert api_key.startswith("abc_")
    connection_id = created["connection"]["id"]
    headers = {"Authorization": f"Bearer {api_key}"}

    assert client.get("/api/search", headers=headers, params={"q": "test"}).status_code == 200
    denied = client.post(
        "/api/memories",
        headers=headers,
        json={"title": "nope", "content": "nope", "project_id": project["id"]},
    )
    assert denied.status_code == 403
    assert client.get("/api/connections", headers=headers).status_code == 403

    # project scoping is enforced on explicit project filters
    other = client.post(
        "/api/projects", headers=admin_headers, json={"name": f"OTHER {project['id']}"}
    ).json()
    assert client.get("/api/memories", headers=headers, params={"project": other["id"]}).status_code == 403

    rotated = client.post(f"/api/connections/{connection_id}/rotate", headers=admin_headers)
    assert rotated.status_code == 200
    assert rotated.json()["api_key"] != api_key
    assert client.get("/api/search", headers=headers, params={"q": "test"}).status_code == 401

    revoked = client.post(f"/api/connections/{connection_id}/revoke", headers=admin_headers)
    assert revoked.status_code == 200
    new_headers = {"Authorization": f"Bearer {rotated.json()['api_key']}"}
    assert client.get("/api/search", headers=new_headers, params={"q": "test"}).status_code == 401


def test_mcp_protocol(client, admin_headers, project):
    def rpc(method, params=None, rpc_id=1):
        return client.post(
            "/mcp",
            headers=admin_headers,
            json={"jsonrpc": "2.0", "id": rpc_id, "method": method, "params": params or {}},
        )

    init = rpc("initialize")
    assert init.status_code == 200
    assert init.json()["result"]["protocolVersion"]
    assert "tools" in init.json()["result"]["capabilities"]

    tools = rpc("tools/list")
    names = {tool["name"] for tool in tools.json()["result"]["tools"]}
    assert {"memory_search", "memory_remember", "memory_update", "project_context", "memory_conflicts"} <= names

    called = rpc(
        "tools/call",
        {"name": "memory_search", "arguments": {"query": "test", "project": project["name"]}},
    )
    assert called.status_code == 200
    assert called.json()["result"]["isError"] is False

    created = rpc(
        "tools/call",
        {
            "name": "memory_remember",
            "arguments": {
                "title": "MCP written memory",
                "content": "Stored through the Model Context Protocol tool surface.",
                "project": project["id"],
                "layer": "knowledge",
                "tags": ["mcp"],
            },
        },
    )
    assert created.status_code == 200
    payload = json.loads(created.json()["result"]["content"][0]["text"])
    assert payload["stored"] is True

    unknown = rpc("does/not/exist")
    assert unknown.status_code == 200
    assert unknown.json()["error"]["code"] == -32601


def test_admin_export_and_backup(client, admin_headers, project):
    exported = client.get("/api/export", headers=admin_headers)
    assert exported.status_code == 200
    payload = exported.json()
    assert "memories" in payload["tables"]
    assert all("key_hash" not in row for row in payload["tables"]["connections"])

    backup = client.get("/api/backup/sqlite", headers=admin_headers)
    assert backup.status_code == 200
    from pathlib import Path

    assert Path(backup.json()["path"]).exists()

    reindexed = client.post("/api/admin/reindex", headers=admin_headers)
    assert reindexed.status_code == 200
    assert reindexed.json()["reindexed"] >= 1


def test_dashboard_and_graph(client, admin_headers, project):
    create_memory(
        client,
        admin_headers,
        project["id"],
        title="Dashboard fixture",
        content="A memory used by the dashboard test.",
        tags=["dashboard"],
    )
    dashboard = client.get("/api/dashboard", headers=admin_headers)
    assert dashboard.status_code == 200
    data = dashboard.json()
    assert data["stats"]["memories"] >= 1
    assert data["projects"]

    graph = client.get("/api/graph", headers=admin_headers).json()
    assert graph["nodes"]
    assert any(node["project_id"] == project["id"] for node in graph["nodes"])
