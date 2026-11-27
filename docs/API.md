# API Reference

Base URL: `http://127.0.0.1:8765`

Interactive OpenAPI docs: `http://127.0.0.1:8765/docs`

## Authentication

Two credential types are accepted:

```http
Authorization: Bearer abc_xxxxxxxx_yyyyyyyyyyyyyyyy
```

```http
X-API-Key: abc_xxxxxxxx_yyyyyyyyyyyyyyyy
```

- The **operator token** (`data/console-token.txt`, also set as the console cookie) grants
  `read`, `write`, `admin`.
- **Connection keys** created from the console carry exactly the scopes and project restrictions
  assigned to them.

| Scope | Allows |
| --- | --- |
| `read` | session, dashboard, memories list/detail, search, projects, conflicts, activity, graph |
| `write` | create/update/verify/archive memories, create projects, resolve conflicts |
| `admin` | connections, backup, export, reindex, hard delete |

Errors use standard HTTP status codes and a JSON body:

```json
{ "detail": "This credential lacks the 'write' scope." }
```

| Code | Meaning |
| --- | --- |
| 400 | invalid payload / unknown layer, kind, status or mode |
| 401 | missing or invalid credentials |
| 403 | insufficient scope or project restriction |
| 404 | memory, project, conflict or connection not found |
| 409 | duplicate project name |
| 422 | schema validation (FastAPI) |

## Public endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/healthz` | liveness + memory count (no auth) |
| `GET` | `/` | console UI (issues loopback session cookie) |
| `GET` | `/docs` | OpenAPI UI |

## Session and dashboard

### `GET /api/session`

Returns the actor, layer catalogue, kinds, embedding provider, endpoints and project summaries.

```json
{
  "actor": { "id": "operator", "name": "Operator", "kind": "operator", "scopes": ["admin", "read", "write"] },
  "app": { "name": "AI BRAIN CORE", "tagline": "Unified Memory Engine", "version": "1.0.0" },
  "layers": { "semantic": { "label": "Long-term memory", "color": "#5eead4" } },
  "embedding": { "provider": "hash", "model": "abc-hash-512", "dim": 512 }
}
```

### `GET /api/dashboard`

Stats, recent activity, recent memories, projects, open conflicts and connection list for the
console home screen.

### `GET /api/stats`

Counts by layer/status/kind, 14-day timeline, top tags, storage bytes, confidence and health
signals (`unverified`, `stale`).

## Memories

### `GET /api/memories`

| Query | Default | Notes |
| --- | --- | --- |
| `project` | — | project id |
| `layer` | — | one of the five layers |
| `kind` | — | fact, decision, status, plan, assumption, note, document, error, preference |
| `status` | `active` | `active`, `superseded`, `archived`, `disputed`, `all` |
| `tag` | — | exact tag |
| `q` | — | substring filter (use `/api/search` for ranking) |
| `sort` | `updated` | `updated`, `created`, `confidence`, `importance`, `title` |
| `limit` / `offset` | 50 / 0 | max 200 |

```json
{
  "items": [
    {
      "id": "mem_1a2b3c4d5e6f",
      "project_id": "prj_livearena",
      "project_name": "LIVE ARENA",
      "layer": "project",
      "kind": "fact",
      "title": "LIVE ARENA ใช้ HTML5 Canvas + JavaScript",
      "content": "…",
      "tags": ["stack", "html5"],
      "confidence": 0.98,
      "importance": 5,
      "status": "active",
      "created_at": "2026-11-06T10:00:00+00:00",
      "updated_at": "2026-11-06T10:00:00+00:00"
    }
  ],
  "total": 46,
  "limit": 50,
  "offset": 0
}
```

### `POST /api/memories` — scope `write`

```json
{
  "title": "ตัดสินใจใช้ SQLite เก็บ leaderboard",
  "content": "เริ่มจาก SQLite ก่อน ย้ายไป Postgres เมื่อผู้เล่นเกิน 10,000",
  "project_id": "prj_livearena",
  "layer": "project",
  "kind": "decision",
  "tags": ["leaderboard", "storage"],
  "confidence": 0.8,
  "importance": 4,
  "source_type": "agent",
  "source_ref": "session:abc-042",
  "summary": ""
}
```

Response (`201`):

```json
{
  "memory": { "id": "mem_…", "title": "…", "status": "active" },
  "duplicate": false,
  "conflicts": [ { "id": "cnf_…", "reason": "numeric-drift", "severity": 0.72, "other_title": "…" } ],
  "links": ["mem_…"],
  "superseded": []
}
```

- Identical `title + content` inside the same project returns `200` with `duplicate: true` and
  the existing memory — no duplicate row is created.
- Similar neighbours (cosine ≥ 0.24) are linked automatically as `related`.
- A new `episodic/status` memory supersedes previous active status memories in that project.
- At most two contradictions are recorded per write.

### `GET /api/memories/{id}` — scope `read`

Returns the memory plus `links`, `versions`, open `conflicts`, `project_name`. Each read
increments `access_count` and appends an activity entry.

### `PATCH /api/memories/{id}` — scope `write`

Any subset of: `title`, `content`, `project_id`, `layer`, `kind`, `summary`, `tags`,
`confidence`, `importance`, `status`, `source_type`, `source_ref`, `source_agent`, `author`,
`pinned`, `change_note`.

Changing content re-embeds the memory, records a new version and re-runs conflict detection.

```json
{
  "content": "ยืนยันแล้ว: SQLite รองรับ 10,000 ผู้เล่น",
  "confidence": 0.95,
  "change_note": "ยืนยัน limit จาก playtest"
}
```

Response: `{ "memory": {...}, "changed": ["confidence", "content"], "conflicts": [...] }`

### Other memory routes

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/api/memories/{id}/verify` | set `last_verified_at`, clear `disputed` |
| `DELETE` | `/api/memories/{id}` | archive (soft delete) |
| `DELETE` | `/api/memories/{id}?hard=true` | permanent delete, scope `admin` |
| `POST` | `/api/memories/{id}/links` | `{ "to_id": "mem_…", "relation": "supports" }` |

## Search

### `GET /api/search`

| Query | Default | Notes |
| --- | --- | --- |
| `q` | required | Thai or English |
| `project` / `layer` / `kind` | — | filters |
| `mode` | `hybrid` | `hybrid`, `keyword`, `vector` |
| `limit` | 25 | max 100 |

```json
{
  "query": "ระบบควบคุมตัวละคร",
  "count": 2,
  "mode": "hybrid",
  "items": [
    {
      "id": "mem_…",
      "title": "งานล่าสุด: ระบบควบคุมตัวละคร",
      "score": 1.0,
      "match": ["keyword", "semantic"],
      "keyword_score": 0.51,
      "vector_score": 0.28,
      "confidence": 0.93
    }
  ]
}
```

`score` is normalized to 0–1 relative to the best hit in that query. Each search is recorded in
the activity ledger with the query text and result count.

## Projects

| Method | Path | Scope | Body |
| --- | --- | --- | --- |
| `GET` | `/api/projects` | read | — |
| `POST` | `/api/projects` | write | `{ "name", "description" }` |
| `PATCH` | `/api/projects/{id}` | write | `{ "name"?, "description"?, "status"?, "accent"? }` |

Project objects include `memory_count`, per-layer counts, `open_conflicts` and `last_activity`.

## Connections

| Method | Path | Scope | Description |
| --- | --- | --- | --- |
| `GET` | `/api/connections` | admin | list (never returns hashes) |
| `POST` | `/api/connections` | admin | create and reveal a key once |
| `POST` | `/api/connections/{id}/rotate` | admin | new key, old key invalid immediately |
| `POST` | `/api/connections/{id}/revoke` | admin | disable the connection |

```json
{
  "name": "Claude Code",
  "provider": "claude",
  "model": "claude-sonnet-4.5",
  "description": "implements LIVE ARENA features",
  "scopes": ["read", "write"],
  "project_scope": ["prj_livearena"]
}
```

Response (`201`):

```json
{
  "connection": { "id": "con_…", "name": "Claude Code", "scopes": ["read", "write"], "status": "active" },
  "api_key": "abc_1a2b3c4d5e_…",
  "notice": "Store this key now — it is shown only once."
}
```

## Conflicts

### `GET /api/conflicts?status=open&project=…`

Returns pairs with `a_title`, `b_title`, both contents, `reason`, `severity`, `detail` and
`project_name`.

### `POST /api/conflicts/{id}/resolve` — scope `write`

```json
{ "resolution": "keep_a", "note": "8 players is the confirmed limit" }
```

`keep_a` / `keep_b` supersede the other side and add a `supersedes` link. `dismissed` closes the
item without touching memories. `merged` marks the pair reviewed. Response is the resolved
conflict row.

## Activity

### `GET /api/activity?limit=60&project=…`

```json
{
  "items": [
    {
      "id": 412,
      "ts": "2026-11-27T09:12:04+00:00",
      "actor": "Claude",
      "actor_id": "con_…",
      "action": "create",
      "channel": "api",
      "memory_id": "mem_…",
      "project_id": "prj_livearena",
      "detail": "[project/decision] …"
    }
  ]
}
```

Actions: `create`, `read`, `update`, `verify`, `archive`, `delete`, `search`, `dedupe`, `link`,
`resolve`, `project.create`, `project.update`, `connection.create`, `connection.rotate`,
`connection.revoke`, `admin.backup`, `admin.reindex`.

## Graph

### `GET /api/graph?project=…&limit=400`

```json
{
  "nodes": [
    { "id": "mem_…", "label": "…", "layer": "project", "kind": "fact",
      "project_id": "prj_livearena", "confidence": 0.95, "status": "active",
      "importance": 5, "updated_at": "…", "degree": 4 }
  ],
  "links": [
    { "source": "mem_a", "target": "mem_b", "relation": "supports", "weight": 1.0 }
  ]
}
```

Open conflicts are added as `relation: "contradicts"` edges.

## Admin

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/api/admin/reindex` | recompute all embeddings and rebuild FTS |
| `GET` | `/api/backup/sqlite` | online SQLite backup into `data/backups/` |
| `GET` | `/api/export` | full JSON export (no key hashes, no vectors) |

## MCP (JSON-RPC 2.0)

`POST /mcp` with the same Bearer key.

```json
{ "jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {} }
```

```json
{ "jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {} }
```

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "method": "tools/call",
  "params": {
    "name": "memory_remember",
    "arguments": {
      "title": "ปุ่มโจมตีเลื่อนขึ้น 12px",
      "content": "แก้แล้วบนมือถือ 375px",
      "project": "LIVE ARENA",
      "layer": "working",
      "tags": ["mobile", "ui"]
    }
  }
}
```

Tool results are returned in MCP shape:

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "result": {
    "content": [{ "type": "text", "text": "{ \"stored\": true, \"id\": \"mem_…\", … }" }],
    "isError": false
  }
}
```

`project` accepts a project id, slug or exact name. Tools enforce scopes: `memory_remember` and
`memory_update` require `write`; the rest require `read`. Notifications return `202` with an
empty body. Unknown methods return `-32601`; malformed JSON returns `-32700`.
