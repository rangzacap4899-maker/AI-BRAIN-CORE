# AI BRAIN CORE

**Unified memory engine for every AI you use** — one local, provider-agnostic memory fabric that
ChatGPT, Claude, a local Ollama model and autonomous agents can all read and write.

> แนวคิด: AI แต่ละตัวไม่ต้องจำเอง — ระบบความจำอยู่แยกจากโมเดล ทุกตัวที่ได้รับอนุญาตเข้าถึง
> "สมอง" ชุดเดียวกันได้ และเปลี่ยนโมเดลได้โดยไม่ต้องเริ่มสอนใหม่

![Dashboard](docs/screenshots/dashboard.png)

---

## ทำไมต้องมี AI BRAIN CORE

แชทแต่ละครั้งจบลงพร้อมบริบทที่หายไป และแต่ละโมเดลเก็บความจำของตัวเองแยกกัน — เปลี่ยนค่าย
ก็ต้องเริ่มเล่าทุกอย่างใหม่ AI BRAIN CORE แก้ปัญหานั้นด้วยการย้ายความจำออกมาเป็นระบบของเราเอง:

- **Provider-agnostic** — ความจำไม่ผูกกับผู้ให้บริการรายใด เปลี่ยนโมเดลได้ทันที
- **มีแหล่งที่มา** — ทุกความจำบันทึก confidence, source และ version history
- **กล้าถามเมื่อขัดแย้ง** — ข้อมูลที่ขัดกันจะไม่ถูกเขียนทับเงียบ ๆ แต่เข้าคิวให้คนตัดสิน
- **Local-first** — SQLite ไฟล์เดียว ไม่มีคลาวด์ ไม่มี telemetry ข้อมูลอยู่บนเครื่อง

## ฟีเจอร์ใน V1.0

| ด้าน | สิ่งที่มี |
| --- | --- |
| ความจำ 5 ชั้น | long-term / short-term / project / knowledge / working |
| การจัดเก็บ | SQLite (WAL) + FTS5 trigram + embedding vector 512 มิติ |
| การค้นหา | Hybrid: keyword bm25 + cosine similarity + recency/importance boost |
| REST API | FastAPI + OpenAPI ที่ `/docs` |
| MCP | JSON-RPC tools: `memory_search`, `memory_remember`, `memory_update`, `project_context`, `memory_conflicts` |
| สิทธิ์ | API key ต่อ AI พร้อม scope `read` / `write` / `admin` และจำกัดโปรเจกต์ได้ |
| คุณภาพข้อมูล | versioning, duplicate detection, provenance, confidence, conflict inbox |
| หน้าจอ | Dashboard, Memory Explorer, Memory Graph, Projects, AI Connections, Activity Log, Conflict Review |
| สำรองข้อมูล | JSON export + SQLite online backup |
| ภาษา | ไทยและอังกฤษ (FTS trigram รองรับข้อความไทยที่ไม่มีช่องว่าง) |

## เริ่มใช้งาน

ต้องมี **Python 3.11+** (ทดสอบบน 3.13) และเบราว์เซอร์รุ่นใหม่

```powershell
# ในโฟลเดอร์โปรเจกต์
.\start.ps1
```

สคริปต์จะสร้าง virtual environment, ติดตั้ง dependencies แล้วเปิด
`http://127.0.0.1:8765` ให้อัตโนมัติ

หรือทำเอง:

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python run.py
```

ครั้งแรกจะสร้างฐานข้อมูล `data/ai_brain_core.db` พร้อมข้อมูลเดโม 46 ความจำ
ใน 4 โปรเจกต์ (LIVE ARENA, AI BRAIN CORE, FERROSA MEMORY, CONTENT STUDIO)

> คุกกี้ผู้ดูแลระบบถูกตั้งให้เฉพาะการเปิดจาก `127.0.0.1` / `localhost` เท่านั้น
> token สำรองอยู่ใน `data/console-token.txt` สำหรับเรียก API ด้วย
> `Authorization: Bearer <token>`

### ตัวเลือกบรรทัดคำสั่ง

```text
python run.py --port 9000          # เปลี่ยนพอร์ต (หาเลขว่างถัดไปให้เอง)
python run.py --no-browser         # ไม่เปิดเบราว์เซอร์
python run.py --reload             # โหมดพัฒนา
```

### ตั้งค่าแวดล้อม (ไม่บังคับ)

| ตัวแปร | ค่าเริ่มต้น | ความหมาย |
| --- | --- | --- |
| `ABC_PORT` | `8765` | พอร์ตเริ่มต้น |
| `ABC_DATA_DIR` | `./data` | โฟลเดอร์ฐานข้อมูลและ backup |
| `ABC_DB` | `data/ai_brain_core.db` | ไฟล์ SQLite |
| `ABC_SEED_DEMO` | `1` | ใส่ข้อมูลเดโมเมื่อฐานข้อมูลว่าง |
| `ABC_EMBEDDINGS` | `hash` | `hash` (offline) หรือ `ollama` |
| `ABC_EMBEDDING_MODEL` | ตาม provider | เช่น `nomic-embed-text` |
| `ABC_OLLAMA_URL` | `http://127.0.0.1:11434` | ใช้เมื่อเลือก provider `ollama` |

เปิด vector search แบบ semantic จริงด้วยโมเดลในเครื่อง:

```powershell
$env:ABC_EMBEDDINGS="ollama"; $env:ABC_EMBEDDING_MODEL="nomic-embed-text"
.\.venv\Scripts\python run.py
```

จากนั้นกด **Reindex embeddings** ที่หน้า Dashboard หรือ `POST /api/admin/reindex`

## หน้าจอหลัก

| Memory Explorer | Memory Graph |
| --- | --- |
| ![Explorer](docs/screenshots/memory-explorer.png) | ![Graph](docs/screenshots/memory-graph.png) |

| Memory detail | Conflict review |
| --- | --- |
| ![Detail](docs/screenshots/memory-detail.png) | ![Conflicts](docs/screenshots/conflicts.png) |

| AI Connections | Activity log |
| --- | --- |
| ![Connections](docs/screenshots/connections.png) | ![Activity](docs/screenshots/activity.png) |

## ความจำ 5 ชั้น

| ชั้น | เก็บอะไร | ตัวอย่าง |
| --- | --- | --- |
| `semantic` | ความชอบและข้อเท็จจริงระยะยาวของผู้ใช้ | "ผู้ใช้ชอบ UI โทนมืด" |
| `episodic` | บริบทของงานที่กำลังทำ / สถานะล่าสุด | "งานล่าสุด: ระบบควบคุมตัวละคร" |
| `project` | ข้อเท็จจริง การตัดสินใจ แผน ของโปรเจกต์ | "ใช้ fixed timestep 60Hz" |
| `knowledge` | เอกสาร คู่มือ บทเรียน | "คู่มือ Game Loop" |
| `working` | ผลลัพธ์และข้อผิดพลาดล่าสุด | "บั๊ก: ตัวละครกระตุกที่ 30 FPS" |

ทุกความจำมี `kind` (fact / decision / status / plan / assumption / note / document / error /
preference), `confidence`, `importance`, `source_type`, `source_ref`, `tags` และ version history
เมื่อแก้ไขจะเกิด version ใหม่ ไม่เขียนทับของเดิม

สถานะ `episodic/status` ใหม่จะ supersede ตัวเก่าโดยอัตโนมัติ พร้อมลิงก์ `supersedes`

## การค้นหาแบบ Hybrid

```
query ──► FTS5 trigram (bm25) ──┐
      └─► embedding cosine ─────┴─► fuse 60/40 + recency + importance ─► results
```

- FTS5 trigram ทำให้ค้นภาษาไทยที่ไม่มีช่องว่างได้ เช่น `ควบคุมตัวละคร`
- คำสั้นกว่า 3 ตัวอักษร เช่น `AI` จะ fallback เป็น substring scan
- ผลลัพธ์ระบุว่ามา จาก `keyword`, `semantic` หรือทั้งคู่

## Conflict inbox (ข้อมูลขัดแย้ง)

ทุกครั้งที่เขียน ระบบจะเทียบกับความจำใกล้เคียงในโปรเจกต์เดียวกัน แล้วตรวจสามสัญญาณ:

1. **Negation** — เนื้อหาเดียวกันแต่กลับทิศ (เช่น "ใช้ WebGL" กับ "ไม่ใช้ WebGL ใน V1")
2. **Numeric drift** — หัวข้อเดียวกันแต่ตัวเลขขัดกัน ("รองรับ 8 คน" กับ "12 คน")
3. **Duplicate title / near-duplicate** — ชื่อเดียวกันแต่รายละเอียดต่าง

ผลลัพธ์จะเข้าคิว **Conflict Review** โดยไม่แก้ข้อมูลเอง ผู้ใช้เลือก
Keep left / Keep right / Dismiss — ฝ่ายที่แพ้จะถูกทำเครื่องหมาย `superseded`
และลิงก์ไปยังฝ่ายที่ชนะ ไม่ถูกลบ

## เชื่อม AI เข้ากับความจำ

### 1) สร้าง API key

ไปที่ **AI Connections → Connect an AI** กำหนดชื่อ, provider, model, scope
(read / write / admin) และจำกัดโปรเจกต์ได้ จากนั้นคัดลอก key (แสดงครั้งเดียว)

### 2) เรียก REST API

```bash
curl -H "Authorization: Bearer abc_xxx_yyy" \
     "http://127.0.0.1:8765/api/search?q=งานล่าสุด&project=prj_livearena"

curl -X POST "http://127.0.0.1:8765/api/memories" \
  -H "Authorization: Bearer abc_xxx_yyy" \
  -H "Content-Type: application/json" \
  -d '{
    "title": "ตัดสินใจใช้ SQLite เก็บ leaderboard",
    "content": "เริ่มจาก SQLite ก่อน ย้ายไป Postgres เมื่อผู้เล่นเกิน 10,000",
    "project_id": "prj_livearena",
    "layer": "project",
    "kind": "decision",
    "tags": ["leaderboard"],
    "confidence": 0.8
  }'
```

### 3) ต่อผ่าน MCP

endpoint: `POST http://127.0.0.1:8765/mcp` (JSON-RPC 2.0, ส่ง key ทาง `Authorization`)

```json
{
  "mcpServers": {
    "ai-brain-core": {
      "type": "http",
      "url": "http://127.0.0.1:8765/mcp",
      "headers": { "Authorization": "Bearer abc_xxx_yyy" }
    }
  }
}
```

เครื่องมือที่ให้บริการ: `memory_search`, `memory_remember`, `memory_update`,
`project_context`, `memory_conflicts`

## โครงสร้างโปรเจกต์

```text
AI BRAIN CORE/
├─ app/
│  ├─ main.py            FastAPI app, routes, session cookie, MCP mount
│  ├─ db.py              schema, SQLite helpers, FTS triggers
│  ├─ embeddings.py      hash embedder (offline) + Ollama provider
│  ├─ search.py          hybrid retrieval
│  ├─ memory_service.py  CRUD, versions, links, stats, backups
│  ├─ conflicts.py       contradiction heuristics + resolution
│  ├─ auth.py            API keys, scopes, project restrictions
│  ├─ mcp.py             JSON-RPC tools
│  ├─ activity.py        audit ledger
│  └─ seed.py            LIVE ARENA demo fabric
├─ web/                  console UI (vanilla JS, canvas force graph)
├─ tests/                pytest suite (11 tests)
├─ docs/                 architecture, API, screenshots
├─ data/                 SQLite database + backups (created at runtime)
├─ run.py                launcher
└─ start.ps1             one-command start on Windows
```

## ทดสอบ

```powershell
.\.venv\Scripts\python -m pytest tests -q
```

ชุดทดสอบครอบคลุม: auth/scopes, CRUD + versioning, dedupe, hybrid search,
conflict detection/resolution, auto-supersede, project restrictions, key rotation/revoke,
MCP tools, export/backup/reindex

## สำรองข้อมูล

- `GET /api/backup/sqlite` — online backup ไปที่ `data/backups/`
- `GET /api/export` — JSON ทั้งฐานข้อมูล (ไม่รวม API key hash และ embedding ที่คำนวณใหม่ได้)
- คัดลอก `data/ai_brain_core.db` ตรง ๆ ก็ได้เมื่อหยุดเซิร์ฟเวอร์

## ความปลอดภัย

- เซิร์ฟเวอร์ผูกกับ `127.0.0.1` เท่านั้นโดยค่าเริ่มต้น
- คุกกี้ผู้ดูแลระบบเป็น HttpOnly + SameSite=Lax และออกให้เฉพาะ request จาก loopback
- API key เก็บเป็น SHA-256 hash แสดงเฉพาะตอนสร้าง/หมุนกุญแจ
- scope และ project scope ถูกบังคับที่ทุก endpoint รวมถึง MCP tools
- Activity log บันทึกทุก read/write/search พร้อมผู้กระทำ

> หมายเหตุ: รุ่นนี้เป็น local single-operator app ไม่ควรเปิดพอร์ตออกอินเทอร์เน็ตโดยตรง
> ถ้าจะใช้ระยะไกลให้วางหลัง reverse proxy ที่มี TLS และระบบยืนยันตัวตนเพิ่ม

## ข้อจำกัดที่รู้อยู่

- Embedding แบบ `hash` เป็น lexical-semantic proxy ไม่ใช่โมเดลภาษา — เปิด `ollama` เพื่อความหมายจริง
- MCP endpoint เป็น JSON-RPC over HTTP แบบพื้นฐาน (initialize / tools list / tools call)
  ยังไม่มี SSE session negotiation ครบตามสเปก Streamable HTTP
- ยังไม่มี multi-user / multi-tenant และ UI รองรับจอเดสก์ท็อปเป็นหลัก
- Conflict detection เป็น heuristic ที่เน้นความแม่นยำระดับ "ชวนตรวจ" ไม่ใช่ NLP เต็มรูปแบบ

## Roadmap

| ระยะ | ขอบเขต | สถานะ |
| --- | --- | --- |
| **V1.0** | ฐานข้อมูลความจำ + REST API + ค้นหา + หน้าจอ + conflict inbox | ✅ พร้อมใช้ |
| **V2.0** | Vector Search จริง (Ollama), MCP ครบ, ความจำอัตโนมัติจาก session | 🟡 MCP พร้อมใช้ · Ollama embedder พร้อมเมื่อมีเซิร์ฟเวอร์ในเครื่อง · auto-capture ยังไม่ทำ |
| **V3.0** | AI Agent จัดการความจำ, วิเคราะห์และเชื่อมโยงองค์ความรู้ | ⬜ ยังไม่เริ่ม |

---

สร้างด้วย Python + FastAPI + SQLite และ vanilla JavaScript — ไม่มี build step, ไม่มี cloud,
ไม่มี telemetry
