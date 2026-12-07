"""Embeddings (Ollama /api/embed) e busca vetorial.

Os vetores ficam na tabela `embedding` (float32, normalizados), um por nó e por modelo. Trocar o
modelo de embeddings não apaga nada: os vetores do novo modelo são gerados em segundo plano e a
busca usa só os do modelo atual. A comparação usa o sqlite-vec (`vec_distance_cosine`) quando a
extensão está carregada e, sem ela, numpy em lotes.
"""

from __future__ import annotations

import hashlib
import logging
import sqlite3
from typing import Any

import numpy as np

from struturaai.core.ai.ollama.client import OllamaError
from struturaai.core.db.connection import transaction
from struturaai.core.repositories.settings import SettingsRepository
from struturaai.core.services.ollama_service import OllamaService
from struturaai.shared.timeutil import utc_now_iso

log = logging.getLogger(__name__)

# Modelos que pedem prefixos de tarefa (melhora bastante a busca).
_PREFIXES = {
    "nomic-embed-text": ("search_document: ", "search_query: "),
    "nomic-embed": ("search_document: ", "search_query: "),
}
BATCH = 16
MAX_CHARS = 2000


def content_hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def _prefixes(model: str) -> tuple[str, str]:
    base = model.split(":")[0].lower()
    for k, v in _PREFIXES.items():
        if base.startswith(k):
            return v
    return ("", "")


def to_blob(vec: list[float] | np.ndarray) -> bytes:
    a = np.asarray(vec, dtype=np.float32)
    n = float(np.linalg.norm(a))
    if n > 0:
        a = a / n
    return a.tobytes()


class EmbeddingService:
    def __init__(self, conn: sqlite3.Connection, settings: SettingsRepository, ollama: OllamaService) -> None:
        self.conn = conn
        self._settings = settings
        self._ollama = ollama
        self.has_vec = self._check_vec()

    def _check_vec(self) -> bool:
        try:
            self.conn.execute("SELECT vec_version()").fetchone()
            return True
        except sqlite3.OperationalError:
            return False

    # ------------------------------------------------------------------ modelo
    def embedding_models(self) -> list[str]:
        return [m["name"] for m in self._ollama.models if "embedding" in (m.get("capabilities") or [])]

    def model(self) -> str | None:
        """Modelo configurado (se instalado) ou o primeiro modelo de embeddings instalado."""
        chosen = self._settings.get_all().get("memory.embedding_model") or ""
        available = self.embedding_models()
        if chosen and chosen in available:
            return chosen
        return available[0] if available else None

    def status(self) -> dict[str, Any]:
        model = self.model()
        total = self.conn.execute("SELECT COUNT(*) FROM node WHERE deleted_at IS NULL AND type<>'conversation'"
                                  ).fetchone()[0]
        done = 0
        if model:
            done = self.conn.execute(
                "SELECT COUNT(*) FROM embedding e JOIN node n ON n.id=e.owner_id WHERE e.model=? "
                "AND n.deleted_at IS NULL AND n.type<>'conversation'", (model,)).fetchone()[0]
        return {"model": model, "available": self.embedding_models(), "indexed": done, "total": total,
                "engine": "sqlite-vec" if self.has_vec else "numpy"}

    # ------------------------------------------------------------------ geração
    async def embed(self, texts: list[str], *, query: bool = False, model: str | None = None) -> list[bytes]:
        model = model or self.model()
        if not model:
            raise OllamaError("Nenhum modelo de embeddings instalado no Ollama")
        doc_p, query_p = _prefixes(model)
        prefix = query_p if query else doc_p
        out: list[bytes] = []
        for i in range(0, len(texts), BATCH):
            chunk = [prefix + t[:MAX_CHARS] for t in texts[i:i + BATCH]]
            vecs = await self._ollama.client.embed(model, chunk, keep_alive="10m")
            out.extend(to_blob(v) for v in vecs)
        return out

    def node_text(self, node_id: str) -> str | None:
        r = self.conn.execute("SELECT type, title, summary, deleted_at FROM node WHERE id=?", (node_id,)).fetchone()
        if r is None or r["deleted_at"] or r["type"] == "conversation":
            return None
        if r["type"] == "memory":
            m = self.conn.execute(
                "SELECT m.text, s.title AS subject FROM memory_item m LEFT JOIN node s ON s.id=m.subject_id "
                "WHERE m.node_id=?", (node_id,)).fetchone()
            if m is None:
                return None
            return f"{m['subject']}: {m['text']}" if m["subject"] else m["text"]
        aliases = [a[0] for a in self.conn.execute("SELECT alias FROM alias WHERE node_id=?", (node_id,))
                   if a[0] != r["title"]]
        parts = [r["title"]]
        if aliases:
            parts.append("também chamado " + ", ".join(aliases))
        if r["summary"]:
            parts.append(r["summary"])
        return ". ".join(parts)

    def stale(self, limit: int = 64) -> list[str]:
        """Nós sem vetor do modelo atual ou com texto alterado desde o último vetor."""
        model = self.model()
        if not model:
            return []
        out = []
        rows = self.conn.execute(
            "SELECT n.id, e.content_hash FROM node n LEFT JOIN embedding e ON e.owner_id=n.id AND e.model=? "
            "WHERE n.deleted_at IS NULL AND n.type<>'conversation' ORDER BY n.updated_at DESC", (model,))
        for r in rows:
            text = self.node_text(r["id"])
            if text and r["content_hash"] != content_hash(text):
                out.append(r["id"])
                if len(out) >= limit:
                    break
        return out

    async def index_nodes(self, node_ids: list[str]) -> int:
        model = self.model()
        if not model or not node_ids:
            return 0
        items = [(nid, t) for nid in node_ids if (t := self.node_text(nid))]
        if not items:
            return 0
        blobs = await self.embed([t for _, t in items], model=model)
        dim = len(blobs[0]) // 4
        now = utc_now_iso()
        with transaction(self.conn):
            for (nid, text), blob in zip(items, blobs, strict=True):
                self.conn.execute(
                    "INSERT INTO embedding(owner_kind, owner_id, model, dim, content_hash, vector, created_at) "
                    "VALUES ('node',?,?,?,?,?,?) ON CONFLICT(owner_kind, owner_id, model) DO UPDATE SET "
                    "dim=excluded.dim, content_hash=excluded.content_hash, vector=excluded.vector, "
                    "created_at=excluded.created_at", (nid, model, dim, content_hash(text), blob, now))
        return len(items)

    # ------------------------------------------------------------------ busca
    def search(self, query_blob: bytes, *, limit: int = 20, min_score: float = 0.0,
               exclude_types: tuple[str, ...] = ("conversation",)) -> list[tuple[str, float]]:
        """(node_id, similaridade de cosseno) em ordem decrescente."""
        model = self.model()
        if not model:
            return []
        dim = len(query_blob) // 4
        ph = ",".join("?" for _ in exclude_types) or "''"
        base = (f"FROM embedding e JOIN node n ON n.id=e.owner_id WHERE e.model=? AND e.dim=? "
                f"AND n.deleted_at IS NULL AND n.type NOT IN ({ph}) "
                f"AND n.id NOT IN (SELECT node_id FROM memory_item WHERE status IN ('superseded','rejected'))")
        if self.has_vec:
            rows = self.conn.execute(
                f"SELECT e.owner_id, 1 - vec_distance_cosine(e.vector, ?) AS sim {base} ORDER BY sim DESC LIMIT ?",
                (query_blob, model, dim, *exclude_types, limit)).fetchall()
            return [(r[0], float(r[1])) for r in rows if r[1] >= min_score]
        q = np.frombuffer(query_blob, dtype=np.float32)
        best: list[tuple[str, float]] = []
        cur = self.conn.execute(f"SELECT e.owner_id, e.vector {base}", (model, dim, *exclude_types))
        while batch := cur.fetchmany(2048):
            ids = [b[0] for b in batch]
            mat = np.frombuffer(b"".join(b[1] for b in batch), dtype=np.float32).reshape(len(batch), dim)
            sims = mat @ q
            best.extend(zip(ids, sims.tolist(), strict=True))
            best.sort(key=lambda x: -x[1])
            del best[limit:]
        return [(i, s) for i, s in best if s >= min_score]

    def similar_to(self, node_id: str, limit: int = 5) -> list[tuple[str, float]]:
        model = self.model()
        if not model:
            return []
        r = self.conn.execute("SELECT vector FROM embedding WHERE owner_id=? AND model=?", (node_id, model)).fetchone()
        if r is None:
            return []
        return [(i, s) for i, s in self.search(r[0], limit=limit + 1) if i != node_id][:limit]
