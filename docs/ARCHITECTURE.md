# Architecture

AI BRAIN CORE is a single-process, local-first memory engine. One FastAPI application serves
both the REST API and the console UI, over one SQLite file.

```
┌──────────────────────────── Browser / AI clients ────────────────────────────┐
│  Console UI (vanilla JS)          REST clients             MCP clients        │
│  cookie session                   Bearer API key           Bearer API key     │
└───────────────┬─────────────────────────┬───────────────────────┬────────────┘
                │ /                       │ /api/*                │ /mcp
        ┌───────▼─────────────────────────▼───────────────────────▼──────┐
        │                        FastAPI application                      │
        │  auth.get_actor → scopes + project restrictions                 │
        │  memory_service · search · conflicts · activity · mcp           │
        └───────────────────────────────┬────────────────────────────────┘
                                        │ one connection per request
                         ┌──────────────▼──────────────┐
                         │  SQLite (WAL)               │
                         │  memories · FTS5 trigram    │
                         │  versions · links           │
                         │  conflicts · activity       │
                         │  projects · connections     │
                         └─────────────────────────────┘
```

## Design principles

1. **Memory outlives the model.** No provider SDK is imported. Any client that can send HTTP
   can use the fabric; deleting a connection never deletes knowledge.
2. **Write with provenance.** A memory without a source, a confidence and a timestamp is not
   trusted. Edits create versions; nothing is silently overwritten.
3. **Disagreement is data.** Contradictions are surfaced for review instead of resolved by
   whichever model wrote last.
4. **Local-first.** SQLite + in-process embeddings by default; no network calls unless you
   explicitly enable the Ollama embedder.
5. **Boring infrastructure.** One database, one process, plain SQL, no ORM, no build step.

## Memory model

| Field | Meaning |
| --- | --- |
| `layer` | semantic / episodic / project / knowledge / working |
| `kind` | fact, decision, status, plan, assumption, note, document, error, preference |
| `confidence` | 0–1, how sure the writer was |
| `importance` | 1–5, used as a small ranking boost |
| `status` | active / superseded / archived / disputed |
| `source_type`, `source_ref` | where it came from (agent, user, document, url, system) |
| `author`, `source_agent` | who wrote it |
| `access_count`, `last_verified_at` | usage and trust signals |
| `content_hash` | exact duplicate detection per project |
| `embedding`, `embedding_model` | float32 vector blob + model identity |

Layers map to kinds by default (`semantic→preference`, `episodic→status`, `project→fact`,
`knowledge→document`, `working→note`), but any combination is allowed.

### Episodic status rotation

When a new `episodic/status` memory is written for a project, previous active status memories
are marked `superseded` and linked with `supersedes`. This keeps "where the work is now"
unambiguous while preserving history.

## Storage schema

```
projects ──< memories ──< memory_versions
                │
                ├──< memory_links (from, to, relation, weight)
                └──< conflicts (memory_a, memory_b, reason, severity)
connections (key_prefix, key_hash, scopes, project_scope)
activity    (actor, action, channel, memory_id, project_id, detail)
settings    (admin_token, schema_version)
memories ──► memory_fts (FTS5 trigram, external content, synced by triggers)
```

`memory_links.relation` ∈ `related | supports | contradicts | supersedes | derived_from`.
`memory_fts` uses the trigram tokenizer so Thai text without spaces is searchable
(`MATCH 'ควบคุมตัวละคร'`), with an `LIKE` fallback for queries under three characters.

## Retrieval

```
keyword_search ──► FTS5 MATCH (AND, then OR fallback) ──► bm25
vector_search  ──► cosine(query, stored embeddings) ──► top-k above 0.12
hybrid_search  ──► 0.60·norm(keyword) + 0.40·norm(vector)
                    + recency boost + importance boost
                    ──► normalize to 0..1 and return
```

Embeddings by default come from a deterministic signed-hashing embedder
(Latin words + prefixes + Thai character trigrams/four-grams, 512 dims, L2-normalized).
It behaves like a compact TF-IDF space: strong for fuzzy lexical recall, honest to the user
about not being a language model. Setting `ABC_EMBEDDINGS=ollama` switches to a real semantic
model served by a local Ollama instance; `/api/admin/reindex` recomputes stored vectors.

## Conflict detection

On every create/update of an active memory, the service compares it with up to twelve nearest
memories in the same project, using embedding cosine plus lexical topic overlap:

| Rule | Trigger | Severity |
| --- | --- | --- |
| `negation` | titles differ in polarity, share a distinctive Latin term or belong to the same topic | 0.85 |
| `numeric-drift` | both titles state numbers that differ, with shared tag/topic | 0.72 |
| `duplicate-title` | title token Jaccard ≥ 0.75, content differs | 0.58 |
| `near-duplicate` | cosine ≥ 0.50 | 0.40 |

At most two conflicts per write are recorded; identical (pair, reason) entries are suppressed.
Resolution `keep_a` / `keep_b` supersedes the losing memory and adds a `supersedes` link;
`dismissed` leaves both untouched. Nothing is ever deleted by conflict review.

## Auth and permissions

- Console: an HttpOnly, SameSite=Lax cookie is issued by `GET /` **only** to loopback clients.
  The token is the operator admin token stored in `settings` and mirrored to
  `data/console-token.txt` for CLI use.
- API: `Authorization: Bearer <key>` (or `X-API-Key`). Keys are stored as SHA-256 hashes with a
  searchable 14-character prefix; the plaintext is shown once at creation.
- Scopes: `read` (search/list/detail/graph), `write` (create/update/verify/archive/resolve),
  `admin` (connections, backup, export, reindex, hard delete).
- Project restrictions: a connection may be limited to a set of project ids. Filters and
  write payloads are checked against that set; graph results are filtered too.

## MCP surface

`POST /mcp` implements JSON-RPC 2.0: `initialize`, `ping`, `tools/list`, `tools/call`.
Tools map to service operations and honour the same scopes:

| Tool | Scope | Purpose |
| --- | --- | --- |
| `memory_search` | read | hybrid search, returns compact results |
| `memory_remember` | write | create with dedupe + auto-links + conflict check |
| `memory_update` | write | patch, version, re-embed, recheck conflicts |
| `project_context` | read | latest status, decisions, facts, open conflicts |
| `memory_conflicts` | read | unresolved contradictions |

The transport is plain HTTP JSON-RPC (no SSE session management yet); it is compatible with
the MCP tool schema and works behind any small HTTP shim.

## Concurrency and durability

- WAL mode, `busy_timeout=5000`, `synchronous=NORMAL`; a fresh connection per request with
  `check_same_thread=False` because FastAPI runs sync handlers in a worker pool.
- Multi-statement writes are wrapped in explicit commits inside the service; conflicts,
  versions, links and activity are written in the same transaction as the memory.
- SQLite's online backup API powers `/api/backup/sqlite`.

## Scaling notes

The schema is intentionally portable to Postgres + pgvector when a single file is no longer
enough. The service layer isolates SQL behind helpers; retrieval already separates keyword and
vector paths. For larger corpora, replace the linear cosine scan with an ANN index and move
conflict detection to a background job queue.
