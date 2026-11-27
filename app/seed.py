"""Demo memory fabric for the LIVE ARENA / AI BRAIN CORE narrative.

Seeding runs once (when the memories table is empty) and is entirely local.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

from . import config, db
from .auth import Actor

OPERATOR = Actor(id="operator", name="Operator", kind="operator", scopes={"read", "write", "admin"})

PROJECTS = [
    {
        "id": "prj_livearena",
        "name": "LIVE ARENA",
        "slug": "live-arena",
        "accent": "#f0b45f",
        "description": "เกมต่อสู้ HTML5 Canvas เล่นได้หลายคน สร้างด้วย JavaScript ล้วน",
    },
    {
        "id": "prj_braincore",
        "name": "AI BRAIN CORE",
        "slug": "ai-brain-core",
        "accent": "#5eead4",
        "description": "ระบบความจำกลางให้ AI ทุกตัวอ่าน/เขียนชุดความจำเดียวกัน",
    },
    {
        "id": "prj_ferrosa",
        "name": "FERROSA MEMORY",
        "slug": "ferrosa-memory",
        "accent": "#a78bfa",
        "description": "Knowledge graph console สำหรับสำรวจความสัมพันธ์ของหน่วยความจำ",
    },
    {
        "id": "prj_content",
        "name": "CONTENT STUDIO",
        "slug": "content-studio",
        "accent": "#6ea8fe",
        "description": "ไปป์ไลน์เขียนเนื้อหาภาษาไทยและสรุปเอกสารด้วย AI",
    },
]

# (project, layer, kind, title, content, tags, confidence, importance, source_type, source_ref, days_ago)
MEMORIES = [
    # ---------------- LIVE ARENA ----------------
    ("prj_livearena", "project", "fact",
     "LIVE ARENA ใช้ HTML5 Canvas + JavaScript",
     "โปรเจกต์ LIVE ARENA เป็นเกมต่อสู้ 2D ที่รันบนเบราว์เซอร์ ใช้ HTML5 Canvas สำหรับเรนเดอร์ และ JavaScript (ES modules) สำหรับลอจิกเกม ไม่มี framework หนัก ๆ",
     ["stack", "html5", "javascript"], 0.98, 5, "user", "https://github.com/live-arena/spec", 21),
    ("prj_livearena", "project", "fact",
     "โครงสร้างไฟล์หลักของ LIVE ARENA",
     "ไฟล์หลัก: index.html (canvas + HUD), src/game.js (main loop), src/physics.js (collision), src/input.js (คีย์บอร์ด/เกมแพด), src/net.js (WebSocket sync), assets/",
     ["structure", "code"], 0.95, 4, "agent", "repo:live-arena", 20),
    ("prj_livearena", "episodic", "status",
     "งานล่าสุด: ระบบ collision และ hitbox",
     "เสร็จระบบ collision แบบ AABB และ hitbox ของท่าโจมตีพื้นฐาน 3 ท่า เทสผ่านใน Chrome แล้ว ยังเหลือท่าไม้ตาย",
     ["collision", "progress"], 0.9, 4, "agent", "session:live-arena-018", 9),
    ("prj_livearena", "project", "decision",
     "ใช้ fixed timestep 60Hz กับ accumulator",
     "เลือกใช้ game loop แบบ fixed timestep 60Hz พร้อม accumulator เพื่อให้ฟิสิกส์เสถียรแม้ FPS จะแกว่ง และใช้ requestAnimationFrame เป็นตัวขับ",
     ["game-loop", "architecture"], 0.92, 4, "agent", "repo:live-arena/src/game.js", 8),
    ("prj_livearena", "working", "error",
     "บั๊ก: ตัวละครกระตุกเมื่อ FPS ต่ำ",
     "พบว่าตัวละครกระตุกเมื่อเครื่องเหลือ 30 FPS สาเหตุคือฟิสิกส์ผูกกับ delta time ตรง ๆ แก้โดยเพิ่ม accumulator clamp ที่ 250ms และ interpolate ตำแหน่งเรนเดอร์",
     ["bug", "performance"], 0.88, 4, "agent", "issue:LA-42", 7),
    ("prj_livearena", "project", "decision",
     "ไม่ใช้ WebGL ใน V1",
     "ทีมตัดสินใจใช้ Canvas 2D ต่อใน V1 เพื่อลดความซับซ้อน จะพิจารณา WebGL หลัง V1.0 เปิดตัวและมีผู้เล่นจริง",
     ["rendering", "scope"], 0.85, 3, "user", "meeting:2026-10-02", 18),
    ("prj_livearena", "project", "fact",
     "ห้องเล่นสูงสุด 8 คนต่อแมตช์",
     "เซิร์ฟเวอร์เกมออกแบบให้รองรับผู้เล่นพร้อมกันสูงสุด 8 คนต่อห้อง (4v4) โดยใช้ WebSocket relay หนึ่งตัวต่อห้อง",
     ["netcode", "limit"], 0.9, 5, "agent", "net.js:MAX_PLAYERS", 6),
    ("prj_livearena", "project", "assumption",
     "สันนิษฐานว่าต้องรองรับ 12 คนในโหมดทัวร์นาเมนต์",
     "ยังไม่ยืนยัน: ถ้าจัดทัวร์นาเมนต์อาจต้องเปิดห้อง 12 คน ซึ่งต้องปรับ netcode และ UI lobby เพิ่ม",
     ["netcode", "open-question"], 0.45, 3, "agent", "note:tournament", 5),
    ("prj_livearena", "knowledge", "document",
     "คู่มือ Game Loop สำหรับ Canvas",
     "สรุปหลักการ game loop: requestAnimationFrame ไม่การันตี 60Hz, ควรแยก update ออกจาก render, ใช้ accumulator สำหรับฟิสิกส์คงที่ และ clamp delta ไม่ให้เกิน 250ms",
     ["game-loop", "guide"], 0.97, 3, "document", "docs/game-loop.md", 14),
    ("prj_livearena", "project", "plan",
     "แผนถัดไป: ระบบจัดอันดับผู้เล่น",
     "ลำดับงานถัดไป: 1) leaderboard API 2) หน้าแสดงอันดับในเกม 3) บันทึกสถิติแมตช์ลง localStorage ก่อน แล้วค่อยย้ายไปฐานข้อมูล",
     ["roadmap", "leaderboard"], 0.8, 4, "user", "plan:v1", 4),
    ("prj_livearena", "semantic", "preference",
     "ผู้ใช้ชอบ UI โทนมืดและฟอนต์อ่านง่าย",
     "ผู้ใช้ชอบงานดีไซน์โทนมืด ตัวอักษรใหญ่พออ่านบนจอโน้ตบุ๊ก และไม่ชอบอนิเมชันที่กระพริบถี่",
     ["design", "taste"], 0.8, 3, "user", "conversation:2026-11-10", 12),
    ("prj_livearena", "semantic", "preference",
     "ผู้ใช้สื่อสารภาษาไทยและชอบคำอธิบายสั้น",
     "ผู้ใช้พิมพ์ภาษาไทยและชอบให้สรุปสั้น ตรงประเด็น มีตัวอย่างโค้ดเมื่อจำเป็น",
     ["language", "style"], 0.85, 3, "user", "conversation:2026-11-12", 11),
    ("prj_livearena", "knowledge", "document",
     "ระบบเสียงยังไม่ได้เริ่มทำ",
     "ยังไม่มีระบบเสียงหรือเพลงประกอบ แผนคือใช้ Web Audio API และไฟล์ .ogg เพื่อลดขนาด",
     ["audio", "backlog"], 0.7, 2, "agent", "backlog:audio", 16),
    ("prj_livearena", "episodic", "status",
     "งานล่าสุด: ระบบควบคุมตัวละคร",
     "AI ตัวก่อนหน้าทำระบบควบคุมตัวละคร (เดิน กระโดด ป้องกัน) เสร็จแล้ว ตรวจ input จากคีย์บอร์ดและเกมแพดผ่าน src/input.js",
     ["controls", "progress"], 0.93, 5, "agent", "session:live-arena-021", 1),
    ("prj_livearena", "working", "note",
     "บันทึกการทดสอบล่าสุด",
     "ทดสอบบน Chrome 131 และ Edge 131: ผ่านทั้งคู่ Firefox มีปัญหาการจับเกมแพด ส่วน Safari ยังไม่ได้ทดสอบ",
     ["testing", "browser"], 0.75, 3, "agent", "session:live-arena-021", 1),

    # ---------------- AI BRAIN CORE ----------------
    ("prj_braincore", "project", "decision",
     "ใช้ SQLite เป็นฐานข้อมูลหลักของ AI BRAIN CORE",
     "เลือก SQLite เพราะติดตั้งง่าย ไม่ต้องมีเซิร์ฟเวอร์แยก ใช้ WAL mode และ FTS5 trigram สำหรับค้นหาข้อความภาษาไทย",
     ["storage", "sqlite"], 0.95, 5, "user", "spec:abc-v1", 6),
    ("prj_braincore", "project", "fact",
     "API แยกสิทธิ์ด้วย API key 3 ระดับ",
     "การเชื่อมต่อของ AI แต่ละตัวมี API key ของตัวเอง พร้อม scope read / write / admin และจำกัดโปรเจกต์ที่เข้าถึงได้",
     ["api", "security"], 0.92, 5, "agent", "app/auth.py", 3),
    ("prj_braincore", "project", "fact",
     "ค้นหาแบบไฮบริด: FTS5 + เวกเตอร์",
     "ผลค้นหาผสาน keyword (bm25 จาก FTS5 trigram) กับ cosine similarity ของ embedding โดยให้ keyword 62% และเวกเตอร์ 48% ก่อนปรับด้วยความใหม่และความสำคัญ",
     ["search", "semantic"], 0.9, 4, "agent", "app/search.py", 2),
    ("prj_braincore", "knowledge", "document",
     "Memory API: search / remember / update / verify",
     "REST: GET /api/search, POST /api/memories, PATCH /api/memories/{id}, POST /api/memories/{id}/verify, GET /api/projects, GET /mcp (JSON-RPC สำหรับ MCP)",
     ["api", "mcp"], 0.88, 4, "agent", "docs/API.md", 2),
    ("prj_braincore", "semantic", "preference",
     "ผู้ใช้ต้องการให้ความจำแยกจากตัวโมเดล",
     "ผู้ใช้เน้นว่าความจำต้องไม่ผูกกับผู้ให้บริการรายใดรายหนึ่ง ต้องย้ายค่ายโมเดลได้โดยไม่ต้องสอนใหม่ และให้ผู้ใช้ตรวจสอบ/ลบความจำได้",
     ["principle", "ownership"], 0.95, 5, "user", "brief:abc", 25),
    ("prj_braincore", "episodic", "status",
     "สถานะ: กำลังทำ Dashboard และ Memory Graph",
     "V1.0 ทำฐานข้อมูล + REST API + ค้นหาเสร็จแล้ว กำลังทำหน้าจอ Dashboard, Memory Explorer และกราฟความสัมพันธ์",
     ["status", "ui"], 0.85, 4, "agent", "session:abc-004", 1),
    ("prj_braincore", "project", "plan",
     "Roadmap V1 → V3",
     "V1.0 ฐานข้อมูล + API + ค้นหา, V2.0 Vector Search จริง + MCP + ความจำอัตโนมัติ, V3.0 AI Agent จัดการความจำและเชื่อมโยงความรู้",
     ["roadmap"], 0.9, 5, "user", "brief:abc", 25),
    ("prj_braincore", "project", "decision",
     "ไม่บันทึกทุกข้อความอัตโนมัติ",
     "ระบบจะบันทึกเฉพาะข้อมูลที่ผ่านเกณฑ์: มีแหล่งที่มา ชัดเจน และไม่ซ้ำของเดิม พร้อมแยก fact / assumption / decision ออกจากกัน",
     ["principle", "quality"], 0.9, 5, "user", "brief:abc", 25),
    ("prj_braincore", "working", "error",
     "ข้อผิดพลาดที่พบ: trigram ต้องมีคำค้น 3 ตัวอักษร",
     "FTS5 trigram ไม่จับคำสั้นกว่า 3 ตัวอักษร เช่น 'AI' จึงต้องมี fallback เป็น LIKE scan สำหรับคำสั้น",
     ["bug", "fts"], 0.8, 3, "agent", "app/search.py", 2),

    # ---------------- FERROSA MEMORY ----------------
    ("prj_ferrosa", "project", "fact",
     "Ferrosa console แสดงกราฟ 9,781 โหนด 14,457 เส้น",
     "หน้า Viz แสดงผลรวม 9,781 nodes / 14,457 edges แบ่ง crate: docs 6,620, ferrosa 399, ferrosa-memory 76, other 2,686",
     ["graph", "scale"], 0.95, 4, "agent", "screenshot:ferrosa-viz", 5),
    ("prj_ferrosa", "project", "fact",
     "Ferrosa มี CQL / SPARQL / Datalog explorer",
     "แท็บนำทางประกอบด้วย Home, Viz, CQL Explorer, SPARQL Explorer, Datalog Explorer, Aliases, Rules, Approvals / Explanations",
     ["ui", "features"], 0.9, 3, "agent", "screenshot:ferrosa-nav", 5),
    ("prj_ferrosa", "project", "decision",
     "โทนหน้าจอ: พื้นหลังดำ ค่าความสว่างต่ำ",
     "กราฟใช้จุดสีเขียวอมฟ้าและส้มบนพื้นหลังเกือบดำ ตัวอักษรสีอ่อน เพื่อให้อ่านง่ายและดูเป็นเครื่องมือวิเคราะห์ข้อมูล",
     ["design", "theme"], 0.85, 3, "user", "screenshot:ferrosa-viz", 5),
    ("prj_ferrosa", "knowledge", "document",
     "สรุปสถาปัตยกรรม Knowledge Graph",
     "เครื่องมือสำรวจกราฟความรู้ต้องมี: alias resolution, rule engine, approval workflow และคำอธิบายว่าทำไมระบบจึงเชื่อมสองโหนดเข้าด้วยกัน",
     ["architecture", "knowledge-graph"], 0.8, 3, "document", "notes:ferrosa", 9),
    ("prj_ferrosa", "episodic", "status",
     "สถานะ: เก็บข้อมูลกราฟครบแล้ว",
     "บันทึกภาพหน้าจอและตัวเลขสถิติของ Ferrosa console ไว้เป็น reference สำหรับดีไซน์ Memory Graph ของ AI BRAIN CORE",
     ["reference", "status"], 0.75, 3, "agent", "session:ferrosa-002", 4),

    # ---------------- CONTENT STUDIO ----------------
    ("prj_content", "semantic", "preference",
     "ภาษาไทย: ใช้คำทับศัพท์เฉพาะที่จำเป็น",
     "ผู้ใช้ชอบภาษาไทยที่อ่านลื่น ใช้คำอังกฤษเฉพาะศัพท์เทคนิค เช่น API, embedding, vector database ไม่แปลชื่อเฉพาะ",
     ["style", "thai"], 0.85, 4, "user", "conversation:2026-11-15", 8),
    ("prj_content", "project", "decision",
     "สรุปเอกสารยาวเป็น bullet 5–7 ข้อ",
     "รูปแบบสรุปที่ตกลง: หัวข้อสั้น + bullet 5–7 ข้อ + ระบุสิ่งที่ต้องตัดสินใจแยกออกมา",
     ["format", "summary"], 0.9, 4, "user", "spec:content-v2", 10),
    ("prj_content", "knowledge", "document",
     "คลังคำศัพท์เทคนิคที่ใช้บ่อย",
     "memory engine, provenance (แหล่งที่มา), confidence (ความมั่นใจ), conflict (ข้อมูลขัดแย้ง), semantic search, embedding, MCP",
     ["glossary", "thai"], 0.9, 3, "document", "docs/glossary.md", 12),
    ("prj_content", "episodic", "status",
     "สถานะ: รอตรวจบทความ AI Memory Engine",
     "ร่างบทความ 'AI Memory Engine' เขียนเสร็จ เหลือตรวจคำศัพท์และเพิ่มตัวอย่างการใช้งานจริง",
     ["status", "draft"], 0.8, 3, "agent", "session:content-011", 3),
    ("prj_content", "working", "note",
     "โน้ตจากลูกค้า: ต้องการตารางเปรียบเทียบ",
     "ลูกค้าขอตารางเปรียบเทียบตัวเลือกฐานข้อมูล (SQLite / Postgres / Vector DB) พร้อมข้อดีข้อเสียสั้น ๆ",
     ["feedback"], 0.7, 2, "user", "email:2026-11-20", 2),
    ("prj_content", "semantic", "preference",
     "ผู้ใช้ไม่ชอบคำอธิบายยาวเกิน 3 ย่อหน้า",
     "เนื้อหาต้องกระชับ ไม่เกิน 3 ย่อหน้าต่อหัวข้อ ถ้ายาวให้แยกเป็นตารางหรือ checklist",
     ["style", "length"], 0.8, 3, "user", "conversation:2026-11-18", 6),
    ("prj_livearena", "project", "fact",
     "เรนเดอร์เกมด้วย WebGL เพื่อประสิทธิภาพสูงสุด",
     "บันทึกเก่า: แผนแรกคือเรนเดอร์สไปรต์ทั้งหมดด้วย WebGL เพื่อรีดประสิทธิภาพ แต่ยังไม่ได้เริ่มทำ",
     ["rendering", "webgl"], 0.4, 2, "agent", "note:rendering-v0", 24),
    ("prj_livearena", "working", "error",
     "ทดสอบบนมือถือ: ปุ่มชนกันบนจอเล็ก",
     "บนจอ 375px ปุ่มกระโดดกับปุ่มโจมตีทับกัน ต้องย้ายปุ่มโจมตีขึ้น 12px และเพิ่ม safe-area padding",
     ["mobile", "ui", "bug"], 0.75, 2, "agent", "issue:LA-51", 3),
    ("prj_livearena", "project", "plan",
     "ระบบเสียงใช้ Web Audio API + ไฟล์ .ogg",
     "แผนระบบเสียง: ใช้ Web Audio API เล่นไฟล์ .ogg เพื่อลดขนาด เริ่มจากเสียงพุ่งชนและเสียงชนะก่อน",
     ["audio", "plan"], 0.75, 2, "agent", "plan:audio", 15),
    ("prj_braincore", "project", "fact",
     "ตาราง memories เก็บ embedding เป็น BLOB float32",
     "embedding เก็บใน SQLite เป็น BLOB ของ float32 แบบ little-endian ขนาด 512 มิติ ต่อหนึ่งความจำ คำนวณ cosine ด้วย numpy",
     ["storage", "embedding"], 0.9, 3, "agent", "app/db.py", 4),
    ("prj_braincore", "project", "fact",
     "MCP endpoint ใช้ JSON-RPC 2.0",
     "เปิด /mcp เป็น JSON-RPC 2.0 รองรับ initialize, tools/list, tools/call มี tools: memory_search, memory_remember, memory_update, project_context, memory_conflicts",
     ["mcp", "api"], 0.9, 4, "agent", "app/mcp.py", 2),
    ("prj_braincore", "project", "decision",
     "สำรองข้อมูลด้วย JSON export + SQLite backup",
     "สำรองสองชั้น: export JSON ทั้งฐานข้อมูลสำหรับย้ายระบบ และ SQLite backup API สำหรับกู้คืนเร็ว เก็บใน data/backups",
     ["backup"], 0.85, 3, "user", "brief:abc", 20),
    ("prj_ferrosa", "project", "fact",
     "Alias resolver รวมชื่อซ้ำ 3 รูปแบบ",
     "ระบบ alias รวมชื่อ entity ที่เขียนต่างกัน 3 แบบ (ตัวพิมพ์ใหญ่/เล็ก, ชื่อย่อ, ชื่อเต็ม) ก่อนสร้างโหนดใหม่",
     ["alias", "entity"], 0.8, 3, "agent", "screenshot:ferrosa-aliases", 5),
    ("prj_ferrosa", "knowledge", "document",
     "Approval workflow ต้องมีคำอธิบายทุกครั้ง",
     "ทุกการอนุมัติต้องมีเหตุผลประกอบ และเก็บเป็นคำอธิบายที่ค้นย้อนหลังได้ เพื่อให้ตรวจสอบที่มาของความรู้ได้",
     ["approvals", "governance"], 0.75, 3, "document", "notes:ferrosa", 9),
    ("prj_ferrosa", "project", "fact",
     "Rules engine ใช้งาน 12 กฎ",
     "Rules engine ของ Ferrosa มี 12 กฎที่ทำงานอยู่ เช่น กฎเชื่อมโหนดที่อ้างถึงไฟล์เดียวกัน และกฎกันวงจรความสัมพันธ์",
     ["rules", "engine"], 0.8, 3, "agent", "screenshot:ferrosa-rules", 5),
    ("prj_content", "project", "decision",
     "ใช้ Claude เขียนร่างแรก แล้วตัดต่อเอง",
     "ขั้นตอนเขียน: ให้ Claude ร่างแรกตามโครงที่ตกลง แล้วตัดต่อด้วยมือเพื่อให้เสียงภาษาเป็นธรรมชาติ",
     ["workflow", "writing"], 0.8, 3, "user", "conversation:2026-11-21", 3),
    ("prj_content", "semantic", "preference",
     "ผู้ใช้ชอบบทความที่มีตัวอย่างจริงประกอบ",
     "ทุกหัวข้อควรมีตัวอย่างจริงหรือกรณีศึกษาสั้น ๆ อย่างน้อยหนึ่งตัวอย่าง ไม่ใช่ทฤษฎีล้วน",
     ["style", "examples"], 0.78, 3, "user", "conversation:2026-11-19", 5),
]

CONNECTIONS = [
    ("ChatGPT", "chatgpt", "gpt-5.1", ["read"], "อ่านความจำโปรเจกต์เพื่อทำงานต่อ"),
    ("Claude", "claude", "claude-sonnet-4.5", ["read", "write"], "อ่านและบันทึกความคืบหน้าได้"),
    ("Ollama (local)", "ollama", "llama3.2", ["read"], "โมเดลในเครื่อง อ่านความจำชุดเดียวกัน"),
    ("Memory Agent", "agent", "abc-agent", ["read", "write"], "เอเจนต์อัตโนมัติจัดระเบียบความจำ"),
]

LINKS = [
    ("LIVE ARENA ใช้ HTML5 Canvas + JavaScript", "โครงสร้างไฟล์หลักของ LIVE ARENA", "supports"),
    ("โครงสร้างไฟล์หลักของ LIVE ARENA", "ใช้ fixed timestep 60Hz กับ accumulator", "supports"),
    ("ใช้ fixed timestep 60Hz กับ accumulator", "คู่มือ Game Loop สำหรับ Canvas", "derived_from"),
    ("บั๊ก: ตัวละครกระตุกเมื่อ FPS ต่ำ", "ใช้ fixed timestep 60Hz กับ accumulator", "supports"),
    ("ไม่ใช้ WebGL ใน V1", "LIVE ARENA ใช้ HTML5 Canvas + JavaScript", "supports"),
    ("แผนถัดไป: ระบบจัดอันดับผู้เล่น", "งานล่าสุด: ระบบควบคุมตัวละคร", "derived_from"),
    ("บันทึกการทดสอบล่าสุด", "งานล่าสุด: ระบบควบคุมตัวละคร", "supports"),
    ("ระบบเสียงใช้ Web Audio API + ไฟล์ .ogg", "ระบบเสียงยังไม่ได้เริ่มทำ", "related"),
    ("ทดสอบบนมือถือ: ปุ่มชนกันบนจอเล็ก", "งานล่าสุด: ระบบควบคุมตัวละคร", "related"),
    ("ผู้ใช้ชอบ UI โทนมืดและฟอนต์อ่านง่าย", "ผู้ใช้สื่อสารภาษาไทยและชอบคำอธิบายสั้น", "related"),
    ("ใช้ SQLite เป็นฐานข้อมูลหลักของ AI BRAIN CORE", "ค้นหาแบบไฮบริด: FTS5 + เวกเตอร์", "supports"),
    ("ค้นหาแบบไฮบริด: FTS5 + เวกเตอร์", "Memory API: search / remember / update / verify", "supports"),
    ("API แยกสิทธิ์ด้วย API key 3 ระดับ", "Memory API: search / remember / update / verify", "supports"),
    ("ผู้ใช้ต้องการให้ความจำแยกจากตัวโมเดล", "ไม่บันทึกทุกข้อความอัตโนมัติ", "supports"),
    ("Roadmap V1 → V3", "สถานะ: กำลังทำ Dashboard และ Memory Graph", "supports"),
    ("Roadmap V1 → V3", "ผู้ใช้ต้องการให้ความจำแยกจากตัวโมเดล", "derived_from"),
    ("ข้อผิดพลาดที่พบ: trigram ต้องมีคำค้น 3 ตัวอักษร", "ค้นหาแบบไฮบริด: FTS5 + เวกเตอร์", "supports"),
    ("ตาราง memories เก็บ embedding เป็น BLOB float32", "ใช้ SQLite เป็นฐานข้อมูลหลักของ AI BRAIN CORE", "supports"),
    ("MCP endpoint ใช้ JSON-RPC 2.0", "Memory API: search / remember / update / verify", "supports"),
    ("สำรองข้อมูลด้วย JSON export + SQLite backup", "ใช้ SQLite เป็นฐานข้อมูลหลักของ AI BRAIN CORE", "supports"),
    ("Ferrosa console แสดงกราฟ 9,781 โหนด 14,457 เส้น", "Ferrosa มี CQL / SPARQL / Datalog explorer", "related"),
    ("โทนหน้าจอ: พื้นหลังดำ ค่าความสว่างต่ำ", "Ferrosa console แสดงกราฟ 9,781 โหนด 14,457 เส้น", "related"),
    ("สรุปสถาปัตยกรรม Knowledge Graph", "Ferrosa มี CQL / SPARQL / Datalog explorer", "supports"),
    ("สถานะ: เก็บข้อมูลกราฟครบแล้ว", "Ferrosa console แสดงกราฟ 9,781 โหนด 14,457 เส้น", "supports"),
    ("Alias resolver รวมชื่อซ้ำ 3 รูปแบบ", "Ferrosa console แสดงกราฟ 9,781 โหนด 14,457 เส้น", "supports"),
    ("Rules engine ใช้งาน 12 กฎ", "สรุปสถาปัตยกรรม Knowledge Graph", "supports"),
    ("Approval workflow ต้องมีคำอธิบายทุกครั้ง", "สรุปสถาปัตยกรรม Knowledge Graph", "supports"),
    ("ภาษาไทย: ใช้คำทับศัพท์เฉพาะที่จำเป็น", "คลังคำศัพท์เทคนิคที่ใช้บ่อย", "supports"),
    ("สรุปเอกสารยาวเป็น bullet 5–7 ข้อ", "ผู้ใช้ไม่ชอบคำอธิบายยาวเกิน 3 ย่อหน้า", "supports"),
    ("สถานะ: รอตรวจบทความ AI Memory Engine", "สรุปเอกสารยาวเป็น bullet 5–7 ข้อ", "related"),
    ("โน้ตจากลูกค้า: ต้องการตารางเปรียบเทียบ", "สรุปเอกสารยาวเป็น bullet 5–7 ข้อ", "related"),
    ("ผู้ใช้ชอบบทความที่มีตัวอย่างจริงประกอบ", "สถานะ: รอตรวจบทความ AI Memory Engine", "supports"),
]


def seed(conn: sqlite3.Connection) -> bool:
    if conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0] > 0:
        return False

    now = datetime.now(timezone.utc)
    for project in PROJECTS:
        created = (now - timedelta(days=30)).isoformat(timespec="seconds")
        conn.execute(
            "INSERT OR IGNORE INTO projects(id, name, slug, description, status, accent, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'active', ?, ?, ?)",
            (project["id"], project["name"], project["slug"], project["description"], project["accent"], created, created),
        )
    conn.commit()

    from . import memory_service

    created_ids: list[tuple[str, int]] = []
    id_by_title: dict[str, str] = {}
    for entry in sorted(MEMORIES, key=lambda e: -e[-1]):  # oldest first
        project_id, layer, kind, title, content, tags, confidence, importance, source_type, source_ref, days_ago = entry
        result = memory_service.create_memory(
            conn,
            OPERATOR,
            {
                "project_id": project_id,
                "layer": layer,
                "kind": kind,
                "title": title,
                "content": content,
                "tags": tags,
                "confidence": confidence,
                "importance": importance,
                "source_type": source_type,
                "source_ref": source_ref,
                "author": OPERATOR.name,
            },
        )
        created_ids.append((result["memory"]["id"], days_ago, confidence))
        id_by_title[title] = result["memory"]["id"]

    for from_title, to_title, relation in LINKS:
        source = id_by_title.get(from_title)
        target = id_by_title.get(to_title)
        if not source or not target:
            continue
        conn.execute(
            "INSERT OR IGNORE INTO memory_links(id, from_id, to_id, relation, weight, created_at) "
            "VALUES (?, ?, ?, ?, 1.0, ?)",
            (f"lnk_{uuid.uuid4().hex[:10]}", source, target, relation, db.utcnow()),
        )

    # Topic edges: connect memories that share tags inside the same project.
    rows = conn.execute("SELECT id, project_id, tags FROM memories").fetchall()
    by_project: dict[str, list] = {}
    for row in rows:
        by_project.setdefault(row["project_id"], []).append(
            (row["id"], set(json.loads(row["tags"] or "[]")))
        )
    for project_memories in by_project.values():
        for source_id, source_tags in project_memories:
            candidates = sorted(
                (
                    (len(source_tags & other_tags), other_id, source_tags & other_tags)
                    for other_id, other_tags in project_memories
                    if other_id != source_id and source_id < other_id and source_tags & other_tags
                ),
                reverse=True,
            )
            for shared_count, target_id, shared in candidates[:3]:
                conn.execute(
                    "INSERT OR IGNORE INTO memory_links(id, from_id, to_id, relation, weight, created_at) "
                    "VALUES (?, ?, ?, 'related', ?, ?)",
                    (
                        f"lnk_{uuid.uuid4().hex[:10]}",
                        source_id,
                        target_id,
                        round(0.5 + 0.1 * shared_count, 2),
                        db.utcnow(),
                    ),
                )
    conn.commit()

    # Spread timestamps so the dashboard timeline has a believable history.
    for memory_id, days_ago, confidence in created_ids:
        ts = (now - timedelta(days=days_ago, hours=(hash(memory_id) % 9))).isoformat(timespec="seconds")
        verified = ts if confidence >= 0.75 else None
        conn.execute(
            "UPDATE memories SET created_at = ?, updated_at = ?, last_verified_at = ? WHERE id = ?",
            (ts, ts, verified, memory_id),
        )
        conn.execute(
            "UPDATE activity SET ts = ? WHERE action = 'create' AND memory_id = ?", (ts, memory_id)
        )
    conn.commit()

    from .auth import hash_key

    connectors = []
    for name, provider, model, scopes, description in CONNECTIONS:
        key = f"abc_{secrets.token_hex(5)}_{secrets.token_urlsafe(24)}"
        conn_id = f"con_{uuid.uuid4().hex[:10]}"
        conn.execute(
            "INSERT INTO connections(id, name, provider, model, description, key_prefix, key_hash, scopes, "
            "project_scope, status, created_at, last_seen_at, request_count) VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, 'active', ?, ?, ?)",
            (
                conn_id,
                name,
                provider,
                model,
                description,
                key[:14],
                hash_key(key),
                json.dumps(scopes),
                (now - timedelta(days=20)).isoformat(timespec="seconds"),
                (now - timedelta(hours=2 + hash(name) % 20)).isoformat(timespec="seconds"),
                hash(name) % 400 + 20,
            ),
        )
        connectors.append((name, conn_id))
    conn.commit()

    # A few synthetic read events so the activity ledger looks alive on day one.
    sample = conn.execute("SELECT id, project_id, title FROM memories ORDER BY RANDOM() LIMIT 12").fetchall()
    for index, row in enumerate(sample):
        name, actor_id = connectors[index % len(connectors)]
        ts = (now - timedelta(minutes=15 * (index + 1))).isoformat(timespec="seconds")
        conn.execute(
            "INSERT INTO activity(ts, actor, actor_id, action, channel, memory_id, project_id, detail) "
            "VALUES (?, ?, ?, 'read', 'api', ?, ?, ?)",
            (ts, name, actor_id, row["id"], row["project_id"], f"Read: {row['title']}"),
        )
    conn.commit()
    return True
