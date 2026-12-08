"""Busca híbrida nos documentos: texto (FTS5) + significado (vetores) + nome do arquivo,
combinados por Reciprocal Rank Fusion. Cada resultado aponta arquivo, página ou seção."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from struturaai.core.ai.ollama.client import OllamaError
from struturaai.core.memory.text import fts_query, normalize, tokens
from struturaai.core.memory.vectors import EmbeddingService

log = logging.getLogger(__name__)

RRF_K = 60
EMBED_TIMEOUT_S = 20.0
PER_DOCUMENT = 3
SNIPPET_CHARS = 320

# palavras de pergunta que casariam com qualquer documento
_NOISE = frozenset(
    "qual quais que quem como onde quando quanto quantos o os um uma uns umas em no na nos nas ao aos "
    "por para com sem sobre me meu minha meus minhas seu sua eu voce ele ela isso esse essa este esta "
    "aquele aquela foi ser sao tem ter diz fala falam tenho preciso quero pode podem favor "
    "arquivo arquivos documento documentos pdf encontre encontrar procure procurar busque buscar "
    "mostre mostrar leia ler resuma resumir".split())


def query_terms(text: str) -> str:
    return " ".join(t for t in tokens(text) if t not in _NOISE and len(t) > 1)


def citation(title: str, page_from: int | None, page_to: int | None, location: str | None) -> str:
    if page_from:
        pages = f"p. {page_from}" if not page_to or page_to == page_from else f"p. {page_from}–{page_to}"
        return f"{title}, {pages}"
    return f"{title}, {location}" if location else title


@dataclass
class DocHit:
    document_id: str
    title: str
    path: str
    chunk_id: str | None
    text: str
    page_from: int | None = None
    page_to: int | None = None
    location: str | None = None
    score: float = 0.0
    why: list[str] = field(default_factory=list)

    @property
    def citation(self) -> str:
        return citation(self.title, self.page_from, self.page_to, self.location)

    def snippet(self, terms: str = "") -> str:
        flat = " ".join(self.text.split())
        if len(flat) <= SNIPPET_CHARS:
            return flat
        start, low = 0, flat.lower()
        for t in terms.split():
            i = low.find(t)   # aproximação suficiente (sem acentos o trecho começa do início)
            if i >= 0:
                start = max(0, i - SNIPPET_CHARS // 3)
                break
        return ("…" if start else "") + flat[start:start + SNIPPET_CHARS].rstrip() + "…"

    def to_dict(self, terms: str = "") -> dict[str, Any]:
        return {"document_id": self.document_id, "title": self.title, "path": self.path,
                "folder": str(Path(self.path).parent), "chunk_id": self.chunk_id, "snippet": self.snippet(terms),
                "page_from": self.page_from, "page_to": self.page_to, "location": self.location,
                "citation": self.citation, "why": self.why, "score": round(self.score, 4)}


class DocumentSearch:
    def __init__(self, conn: sqlite3.Connection, vectors: EmbeddingService) -> None:
        self.conn = conn
        self.vectors = vectors

    def _filters(self, root_id: str | None, project_id: str | None, space_id: str | None,
                 document_id: str | None) -> tuple[str, list[Any]]:
        sql, args = " AND n.deleted_at IS NULL", []
        if root_id:
            sql += " AND d.root_id=?"
            args.append(root_id)
        if document_id:
            sql += " AND d.node_id=?"
            args.append(document_id)
        if space_id:
            sql += " AND n.space_id=?"
            args.append(space_id)
        if project_id:
            sql += (" AND d.node_id IN (SELECT src_id FROM edge WHERE dst_id=? AND rel_type='attached_to' "
                    "AND deleted_at IS NULL)")
            args.append(project_id)
        return sql, args

    def _text(self, terms: str, where: str, args: list[Any]) -> list[str]:
        q = fts_query(terms)
        if not q:
            return []
        rows = self.conn.execute(
            "SELECT c.id FROM fts_chunk f JOIN doc_chunk c ON c.rid=f.rowid JOIN document d ON d.node_id=c.document_id "
            f"JOIN node n ON n.id=d.node_id WHERE fts_chunk MATCH ?{where} ORDER BY bm25(fts_chunk) LIMIT 40",
            (q, *args))
        return [r[0] for r in rows]

    async def _semantic(self, query: str, where: str, args: list[Any], min_score: float) -> list[str]:
        model = self.vectors.model()
        if not model:
            return []
        try:
            blob = (await asyncio.wait_for(self.vectors.embed([query], query=True), EMBED_TIMEOUT_S))[0]
        except (OllamaError, TimeoutError) as exc:
            log.info("busca semântica de documentos indisponível: %s", type(exc).__name__)
            return []
        dim = len(blob) // 4
        base = ("FROM embedding e JOIN doc_chunk c ON c.id=e.owner_id JOIN document d ON d.node_id=c.document_id "
                "JOIN node n ON n.id=d.node_id WHERE e.owner_kind='chunk' AND e.model=? AND e.dim=?" + where)
        if self.vectors.has_vec:
            rows = self.conn.execute(
                f"SELECT c.id, 1 - vec_distance_cosine(e.vector, ?) AS sim {base} ORDER BY sim DESC LIMIT 40",
                (blob, model, dim, *args))
            return [r[0] for r in rows if r[1] >= min_score]
        q = np.frombuffer(blob, dtype=np.float32)
        best: list[tuple[str, float]] = []
        cur = self.conn.execute(f"SELECT c.id, e.vector {base}", (model, dim, *args))
        while batch := cur.fetchmany(2048):
            mat = np.frombuffer(b"".join(b[1] for b in batch), dtype=np.float32).reshape(len(batch), dim)
            best.extend(zip([b[0] for b in batch], (mat @ q).tolist(), strict=True))
            best.sort(key=lambda x: -x[1])
            del best[40:]
        return [i for i, s in best if s >= min_score]

    def by_name(self, query: str, where: str = " AND n.deleted_at IS NULL", args: list[Any] | None = None) -> list[str]:
        """Documentos cujo nome (sem extensão) aparece inteiro na consulta, ou que a consulta cita."""
        words = set(normalize(query).split())
        terms = set(query_terms(query).split())
        found: list[tuple[float, str]] = []
        for r in self.conn.execute(
                f"SELECT d.node_id, n.title FROM document d JOIN node n ON n.id=d.node_id WHERE 1=1{where}",
                args or []):
            name = set(normalize(Path(r["title"]).stem.replace("_", " ").replace("-", " ")).split())
            if not name:
                continue
            if name <= words:
                found.append((2.0, r["node_id"]))
            elif terms and len(terms & name) / len(terms) >= 0.5:
                found.append((len(terms & name) / len(name), r["node_id"]))
        found.sort(key=lambda x: -x[0])
        return [i for _, i in found[:10]]

    async def search(self, query: str, *, limit: int = 10, root_id: str | None = None, project_id: str | None = None,
                     space_id: str | None = None, document_id: str | None = None,
                     semantic_min: float = 0.5) -> list[DocHit]:
        where, args = self._filters(root_id, project_id, space_id, document_id)
        terms = query_terms(query)
        lists = {"texto": self._text(terms, where, args),
                 "significado": await self._semantic(query, where, args, semantic_min)}
        named = self.by_name(query, where, args)
        name_chunks: list[str] = []
        empty_named: list[str] = []
        for did in named:
            rows = self.conn.execute("SELECT id FROM doc_chunk WHERE document_id=? ORDER BY ord LIMIT 2", (did,))
            ids = [r[0] for r in rows]
            name_chunks += ids
            if not ids:
                empty_named.append(did)
        lists["nome"] = name_chunks

        scores: dict[str, float] = {}
        why: dict[str, list[str]] = {}
        for name, ids in lists.items():
            for rank, cid in enumerate(ids):
                scores[cid] = scores.get(cid, 0.0) + 1.0 / (RRF_K + rank + 1)
                why.setdefault(cid, []).append(name)

        hits: list[DocHit] = []
        per_doc: dict[str, int] = {}
        for cid, score in sorted(scores.items(), key=lambda x: -x[1]):
            r = self.conn.execute(
                "SELECT c.*, d.path, n.title FROM doc_chunk c JOIN document d ON d.node_id=c.document_id "
                "JOIN node n ON n.id=d.node_id WHERE c.id=?", (cid,)).fetchone()
            if r is None or per_doc.get(r["document_id"], 0) >= PER_DOCUMENT:
                continue
            per_doc[r["document_id"]] = per_doc.get(r["document_id"], 0) + 1
            hits.append(DocHit(r["document_id"], r["title"], r["path"], cid, r["text"], r["page_from"], r["page_to"],
                               r["location"], score, why[cid]))
            if len(hits) >= limit:
                break
        # arquivos sem texto (imagens, digitalizados) ainda podem ser achados pelo nome
        for did in empty_named[: max(0, limit - len(hits))]:
            r = self.conn.execute("SELECT d.path, n.title FROM document d JOIN node n ON n.id=d.node_id "
                                  "WHERE d.node_id=?", (did,)).fetchone()
            hits.append(DocHit(did, r["title"], r["path"], None, "", score=1.0 / (RRF_K + 1), why=["nome"]))
        return hits
