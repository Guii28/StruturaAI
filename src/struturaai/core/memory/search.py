"""Busca híbrida na memória: texto (FTS5) + significado (vetores) + nomes de entidades + vizinhança
no grafo, combinados por Reciprocal Rank Fusion (k=60).

Também monta o bloco de memória que vai no contexto do chat, com as fontes consultadas.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

from struturaai.core.ai.ollama.client import OllamaError
from struturaai.core.memory.store import KIND_LABELS, TYPE_LABELS, MemoryStore, NotFound
from struturaai.core.memory.text import normalize, tokens
from struturaai.core.memory.vectors import EmbeddingService

log = logging.getLogger(__name__)

RRF_K = 60
EMBED_TIMEOUT_S = 20.0
SEMANTIC_MARGIN = 0.06


@dataclass
class Scope:
    """Isolamento por espaço: o que pertence ao espaço atual (ids) e o próprio espaço."""
    space_id: str
    ids: set[str]
    title: str = ""

    def allows_node(self, node_id: str, node_space: str | None) -> bool:
        if node_space:
            return node_space == self.space_id or node_space in self.ids
        return node_id in self.ids

    def allows_memory(self, node_space: str | None, subject_id: str | None) -> bool:
        if node_space:
            return node_space == self.space_id or node_space in self.ids
        return subject_id is None or subject_id in self.ids


@dataclass
class Hit:
    id: str
    type: str
    title: str
    text: str
    score: float
    subject_id: str | None = None
    subject_title: str | None = None
    why: list[str] = field(default_factory=list)
    sim: float | None = None
    space_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "type": self.type, "type_label": TYPE_LABELS.get(self.type, self.type),
                "title": self.title, "text": self.text, "score": round(self.score, 4),
                "subject_id": self.subject_id, "subject_title": self.subject_title, "why": self.why}


class HybridSearch:
    def __init__(self, store: MemoryStore, vectors: EmbeddingService) -> None:
        self.store = store
        self.vectors = vectors

    def entity_mentions(self, query: str) -> list[str]:
        """Entidades cujo nome ou apelido aparece na consulta (n-gramas de 1 a 4 palavras)."""
        words = normalize(query).split()
        found: list[str] = []
        for n in (4, 3, 2, 1):
            for i in range(len(words) - n + 1):
                gram = " ".join(words[i:i + n])
                if n == 1 and (len(gram) < 3 or gram not in tokens(gram)):
                    continue
                for node in self.store.find_by_alias(gram):
                    if node["type"] != "memory" and node["id"] not in found:
                        found.append(node["id"])
        return found

    async def search(self, query: str, *, limit: int = 10, types: list[str] | None = None,
                     semantic_min: float = 0.5, use_vectors: bool = True, scope: Scope | None = None) -> list[Hit]:
        lists: dict[str, list[str]] = {}
        sims: dict[str, float] = {}
        lists["texto"] = [nid for nid, _ in self.store.text_search(query, limit=40)]
        if use_vectors and self.vectors.model():
            try:
                qv = (await asyncio.wait_for(self.vectors.embed([query], query=True), EMBED_TIMEOUT_S))[0]
                vec_hits = self.vectors.search(qv, limit=40, min_score=semantic_min)
                lists["significado"] = [nid for nid, _ in vec_hits]
                sims = dict(vec_hits)
            except (OllamaError, TimeoutError) as exc:
                log.info("busca semântica indisponível: %s", type(exc).__name__)
        mentioned = self.entity_mentions(query)
        if mentioned:
            lists["nome"] = mentioned
            related: list[str] = []
            for eid in mentioned[:5]:
                related += [m["id"] for m in self.store.memories_of(eid)][:15]
                related += [r["other_id"] for r in self.store.relations(eid)][:10]
            lists["relacionado"] = related

        scores: dict[str, float] = {}
        why: dict[str, list[str]] = {}
        for name, ids in lists.items():
            for rank, nid in enumerate(dict.fromkeys(ids)):
                weight = 1.5 if name == "nome" else 1.0
                scores[nid] = scores.get(nid, 0.0) + weight / (RRF_K + rank + 1)
                why.setdefault(nid, []).append(name)

        hits: list[Hit] = []
        for nid, score in sorted(scores.items(), key=lambda x: -x[1]):
            hit = self._hit(nid, score, why[nid])
            if hit is None or (types and hit.type not in types):
                continue
            if scope is not None and not self._in_scope(hit, scope):
                continue
            if nid in sims:
                hit.sim = sims[nid]
                hit.why.append(f"semelhança {sims[nid]:.2f}")
            hits.append(hit)
        # bônus pequeno para o que o usuário confirmou
        for h in hits:
            if h.type == "memory":
                try:
                    if self.store.memory(h.id)["verified"]:
                        h.score += 0.002
                except NotFound:
                    pass
        hits.sort(key=lambda h: -h.score)
        return hits[:limit]

    @staticmethod
    def _in_scope(hit: Hit, scope: Scope) -> bool:
        if hit.type == "memory":
            return scope.allows_memory(hit.space_id, hit.subject_id)
        # pessoa/empresa citada pelo nome é reconhecida mesmo fora do espaço (só os fatos ficam isolados)
        return scope.allows_node(hit.id, hit.space_id) or "nome" in hit.why

    def _hit(self, nid: str, score: float, why: list[str]) -> Hit | None:
        try:
            node = self.store.node(nid)
        except NotFound:
            return None
        if node["type"] == "conversation":
            return None
        if node["type"] == "memory":
            m = self.store.memory(nid)
            if m["status"] in ("superseded", "rejected"):
                return None
            return Hit(nid, "memory", KIND_LABELS.get(m["kind"], m["kind"]), m["text"], score,
                       m["subject_id"], m["subject_title"], list(why), space_id=node["space_id"])
        return Hit(nid, node["type"], node["title"], node["summary"], score, why=list(why),
                   space_id=node["space_id"])

    async def context_for(self, query: str, *, limit: int = 8, semantic_min: float = 0.5,
                          scope: Scope | None = None,
                          exclude_types: tuple[str, ...] = ()) -> tuple[str, list[Hit]]:
        """Bloco de texto para o prompt do chat e as fontes usadas."""
        hits = await self.search(query, limit=limit * 2, semantic_min=semantic_min, scope=scope)
        if not hits:
            return "", []
        chosen: list[Hit] = []
        top_sim = max((h.sim for h in hits if h.sim is not None), default=0.0)
        for h in hits:
            if h.type in exclude_types:
                continue
            signals = {w for w in h.why if not w.startswith("semelhança")}
            # cada fonte precisa de algum sinal além de vizinhança no grafo
            if signals == {"relacionado"} and h.type != "memory":
                continue
            # só pelo significado: precisa estar perto do melhor resultado (corta o "mais ou menos parecido")
            if signals == {"significado"} and (h.sim or 0) < top_sim - SEMANTIC_MARGIN:
                continue
            chosen.append(h)
            if len(chosen) >= limit:
                break
        lines = []
        for i, h in enumerate(chosen, 1):
            if h.type == "memory":
                about = f" (sobre {h.subject_title})" if h.subject_title else ""
                lines.append(f"[{i}] {h.title}{about}: {h.text}")
            else:
                desc = f": {h.text}" if h.text else ""
                rels = self.store.relations(h.id)[:6]
                rel_txt = "; ".join(f"{r['label']} {r['other_title']}" for r in rels)
                lines.append(f"[{i}] {TYPE_LABELS.get(h.type, h.type)} {h.title}{desc}"
                             + (f" ({rel_txt})" if rel_txt else ""))
        where = (f"Você está no espaço “{scope.title}”: priorize o que é deste espaço e não misture com "
                 "informações de outros clientes ou espaços. ") if scope is not None and scope.title else ""
        block = (where + "Informações da memória do usuário que podem ser úteis (registradas por ele antes). "
                 "Use somente se forem relevantes para a pergunta, sem inventar além delas. Quando usar uma, "
                 "cite o número entre colchetes, ex.: [1]. Se a memória não tiver a resposta, diga isso.\n"
                 + "\n".join(lines))
        return block, chosen
