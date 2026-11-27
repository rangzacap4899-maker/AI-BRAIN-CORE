"""Runtime configuration for AI BRAIN CORE.

Everything here is intentionally local-first: a single SQLite file, no cloud
services, no telemetry. Environment variables are optional overrides.
"""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "AI BRAIN CORE"
APP_TAGLINE = "Unified Memory Engine"
VERSION = "1.0.0"

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("ABC_DATA_DIR", str(BASE_DIR / "data")))
BACKUP_DIR = DATA_DIR / "backups"
WEB_DIR = BASE_DIR / "web"
TESTS_DIR = BASE_DIR / "tests"

DB_PATH = Path(os.getenv("ABC_DB", str(DATA_DIR / "ai_brain_core.db")))

HOST = os.getenv("ABC_HOST", "127.0.0.1")
PORT = int(os.getenv("ABC_PORT", "8765"))

# ---------------------------------------------------------------------------
# Embeddings
# ---------------------------------------------------------------------------
# "hash"   – built-in, zero-dependency lexical-semantic hashing embedder.
# "ollama" – call a local Ollama server (e.g. nomic-embed-text) for real
#            semantic vectors. Nothing leaves the machine either way.
EMBEDDING_PROVIDER = os.getenv("ABC_EMBEDDINGS", "hash").strip().lower()
OLLAMA_URL = os.getenv("ABC_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")

if EMBEDDING_PROVIDER == "ollama":
    EMBEDDING_MODEL = os.getenv("ABC_EMBEDDING_MODEL", "nomic-embed-text")
else:
    EMBEDDING_MODEL = os.getenv("ABC_EMBEDDING_MODEL", "abc-hash-512")

EMBEDDING_DIM = int(os.getenv("ABC_EMBEDDING_DIM", "512"))

# ---------------------------------------------------------------------------
# Demo content: seed the LIVE ARENA story from the product brief on first run.
# ---------------------------------------------------------------------------
SEED_DEMO = os.getenv("ABC_SEED_DEMO", "1") not in {"0", "false", "False", "no"}

# Layer taxonomy (five layers of the memory engine).
LAYERS = {
    "semantic": {
        "label": "Long-term memory",
        "label_th": "ความจำระยะยาว",
        "hint": "ผู้ใช้ชอบอะไร ความชอบ ข้อมูลถาวร",
        "color": "#5eead4",
    },
    "episodic": {
        "label": "Short-term memory",
        "label_th": "ความจำระยะสั้น",
        "hint": "งานที่กำลังทำ บริบทปัจจุบัน",
        "color": "#a78bfa",
    },
    "project": {
        "label": "Project memory",
        "label_th": "ความจำโปรเจกต์",
        "hint": "โค้ด สเปก สถานะ และแผนงาน",
        "color": "#f0b45f",
    },
    "knowledge": {
        "label": "Knowledge base",
        "label_th": "คลังความรู้",
        "hint": "เอกสาร คู่มือ และบทเรียน",
        "color": "#6ea8fe",
    },
    "working": {
        "label": "Working memory",
        "label_th": "ความจำใช้งาน",
        "hint": "สิ่งที่เพิ่งทำ ผลลัพธ์ และข้อผิดพลาดล่าสุด",
        "color": "#f472b6",
    },
}

KINDS = ["fact", "decision", "status", "plan", "assumption", "note", "document", "error", "preference"]

LAYER_DEFAULT_KIND = {
    "semantic": "preference",
    "episodic": "status",
    "project": "fact",
    "knowledge": "document",
    "working": "note",
}


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
