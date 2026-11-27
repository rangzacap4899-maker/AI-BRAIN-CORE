"""Pluggable text embeddings.

Two providers are supported:

* ``hash``   – built-in, dependency-free. It maps lowercase Latin words and
  Thai character n-grams into a fixed 512-dim signed-hash space with sublinear
  term frequency weighting. It behaves like a compact TF-IDF space: good for
  fuzzy lexical recall (typos, partial words, reordered phrases) and fully
  offline.
* ``ollama`` – real semantic vectors from a local Ollama model such as
  ``nomic-embed-text``. Enable with ``ABC_EMBEDDINGS=ollama``.

Vectors are stored as little-endian float32 blobs inside SQLite.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import urllib.error
import urllib.request
from functools import lru_cache

import numpy as np

from . import config

THAI_RUN = re.compile(r"[\u0E00-\u0E7F]+")
LATIN_WORD = re.compile(r"[a-z0-9][a-z0-9_+#.\-]*")
WORD_SPLIT = re.compile(r"[^\w\u0E00-\u0E7F]+", re.UNICODE)


def _latin_tokens(text: str) -> list[str]:
    tokens: list[str] = []
    for m in LATIN_WORD.finditer(text):
        word = m.group(0).strip(".-")
        if not word:
            continue
        tokens.append(f"w:{word}")
        if len(word) > 4:
            # prefixes help match inflections / compound identifiers
            tokens.append(f"p:{word[:5]}")
    return tokens


def _thai_tokens(text: str) -> list[str]:
    tokens: list[str] = []
    for run in THAI_RUN.findall(text):
        if len(run) <= 3:
            tokens.append(f"t:{run}")
            continue
        for n in (3, 4):
            if len(run) < n:
                continue
            for i in range(len(run) - n + 1):
                tokens.append(f"t{n}:{run[i:i + n]}")
        # whole words when the author already spaced them out
        for piece in run.split():
            if 2 <= len(piece) <= 12:
                tokens.append(f"t:{piece}")
    return tokens


def tokenize(text: str) -> list[str]:
    lowered = text.lower()
    return _latin_tokens(lowered) + _thai_tokens(lowered)


class HashEmbedder:
    """Signed hashing embedder (deterministic, offline, no model download)."""

    name = "hash"
    model = config.EMBEDDING_MODEL if config.EMBEDDING_PROVIDER == "hash" else "abc-hash-512"
    dim = config.EMBEDDING_DIM

    def embed(self, text: str) -> np.ndarray:
        vec = np.zeros(self.dim, dtype=np.float32)
        counts: dict[str, int] = {}
        for token in tokenize(text):
            counts[token] = counts.get(token, 0) + 1
        for token, count in counts.items():
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if digest[4] & 1 else -1.0
            vec[idx] += sign * (1.0 + math.log(count))
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec /= norm
        return vec


class OllamaEmbedder:
    name = "ollama"

    def __init__(self, url: str, model: str) -> None:
        self.url = url
        self.model = model
        self.dim = 0

    def _post(self, path: str, payload: dict) -> dict:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self.url}{path}", data=data, headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def embed(self, text: str) -> np.ndarray:
        try:
            body = self._post("/api/embed", {"model": self.model, "input": text})
            vector = body["embeddings"][0]
        except (urllib.error.URLError, KeyError, IndexError, json.JSONDecodeError):
            body = self._post("/api/embeddings", {"model": self.model, "prompt": text})
            vector = body["embedding"]
        vec = np.asarray(vector, dtype=np.float32)
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec = vec / norm
        self.dim = int(vec.shape[0])
        return vec


@lru_cache(maxsize=1)
def get_embedder():
    if config.EMBEDDING_PROVIDER == "ollama":
        return OllamaEmbedder(config.OLLAMA_URL, config.EMBEDDING_MODEL)
    return HashEmbedder()


def embed_text(text: str) -> tuple[np.ndarray, str]:
    embedder = get_embedder()
    vec = embedder.embed(text)
    model = f"{embedder.name}:{embedder.model}"
    return vec, model


def to_blob(vec: np.ndarray) -> bytes:
    return np.asarray(vec, dtype="<f4").tobytes()


def from_blob(blob: bytes | memoryview) -> np.ndarray:
    return np.frombuffer(bytes(blob), dtype="<f4")


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    if a.shape != b.shape or a.size == 0:
        return 0.0
    return float(np.dot(a, b))


def memory_text(title: str, content: str, tags: list[str] | None = None, summary: str = "") -> str:
    parts = [title, summary, content, " ".join(tags or [])]
    return "\n".join(p for p in parts if p)
