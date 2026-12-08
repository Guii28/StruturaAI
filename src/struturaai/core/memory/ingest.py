"""Grava o resultado da extração na memória: resolve entidades, evita duplicatas, versiona fatos.

Resolução de uma entidade citada pelo nome:
  1. apelido/nome idêntico (sem acento e sem caixa) → mesma entidade;
  2. busca textual + semelhança de nome ≥ 0.92 → mesma entidade (a grafia nova vira apelido);
     nome de uma palavra contido num único candidato ("Deivis" → "Deivis Souza") → mesma entidade;
  3. semelhança entre 0.75 e 0.92 → entidade nova + sugestão de mesclagem para o usuário decidir;
  4. nada parecido → entidade nova.
A semelhança semântica (vetores) entra depois, na manutenção em segundo plano.

Fatos:
  - texto equivalente a um fato ativo do mesmo sujeito → reforça (não duplica);
  - mesma chave com valor diferente → nova versão (a anterior fica como "substituída"), a menos
    que a anterior tenha sido confirmada ou editada pelo usuário: aí a nova vira sugestão;
  - correção do usuário sempre tem prioridade sobre a IA.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any

from struturaai.core.db.connection import transaction
from struturaai.core.memory.extractor import ENTITY_TYPES_PT, FACT_KINDS_PT, RELATIONS_PT, Extraction
from struturaai.core.memory.store import MemoryStore
from struturaai.core.memory.text import name_similarity, normalize, tokens

MATCH = 0.92
SUGGEST = 0.75
SAME_TEXT = 0.9
FUZZY_SCAN_LIMIT = 5000
SPACE_MEMBER_TYPES = ("person", "organization", "project")
SELF_NAMES = {"usuario", "o usuario", "eu", "voce", "user"}


def text_similarity(a: str, b: str) -> float:
    na, nb = normalize(a), normalize(b)
    if not na or not nb:
        return 0.0
    return 1.0 if na == nb else SequenceMatcher(None, na, nb).ratio()


def same_fact(a: str, b: str) -> bool:
    """Mesmo conteúdo, mesmo que um seja mais completo ("dono da clínica" ~ "dono da clínica, em Curitiba").
    Valores diferentes (telefones, datas) não batem, porque os números não estão contidos."""
    if text_similarity(a, b) >= SAME_TEXT:
        return True
    ta, tb = set(tokens(a)), set(tokens(b))
    small, big = sorted((ta, tb), key=len)
    return len(small) >= 3 and len(small & big) / len(small) >= 0.85


@dataclass
class IngestResult:
    entities_created: list[str] = field(default_factory=list)
    entities_matched: list[str] = field(default_factory=list)
    facts_created: list[str] = field(default_factory=list)
    facts_reinforced: list[str] = field(default_factory=list)
    facts_superseded: list[str] = field(default_factory=list)
    facts_suggested: list[str] = field(default_factory=list)
    facts_updated: list[list[str]] = field(default_factory=list)   # [id, texto anterior]
    edges_created: list[str] = field(default_factory=list)
    merge_suggestions: int = 0
    skipped_low_confidence: int = 0

    @property
    def changed(self) -> bool:
        return bool(self.entities_created or self.facts_created or self.facts_reinforced
                    or self.edges_created or self.facts_suggested)

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items()}


class EntityResolver:
    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    def resolve(self, name: str, type_: str) -> tuple[dict[str, Any] | None, list[tuple[dict[str, Any], float]]]:
        """(entidade encontrada ou None, candidatos parecidos para sugerir mesclagem)."""
        exact = self.store.find_by_alias(name)
        same_type = [n for n in exact if n["type"] == type_]
        if same_type:
            return same_type[0], []
        if len(exact) == 1 and exact[0]["type"] != "memory":
            return exact[0], []   # mesmo nome, tipo classificado diferente: confia no cadastro existente
        best: dict[str, float] = {}
        for cand in self.store.candidates(name, limit=15):
            if cand["type"] == type_:
                names = [cand["title"], *self.store.aliases(cand["id"])]
                best[cand["id"]] = max(name_similarity(name, n) for n in names)
        # grafias com erro de digitação não aparecem na busca textual: compara com todos os nomes do tipo
        rows = self.store.conn.execute(
            "SELECT a.node_id, a.alias FROM alias a JOIN node n ON n.id=a.node_id WHERE n.type=? "
            "AND n.deleted_at IS NULL LIMIT ?", (type_, FUZZY_SCAN_LIMIT)).fetchall()
        for node_id, alias in rows:
            score = name_similarity(name, alias)
            if score > best.get(node_id, 0.0):
                best[node_id] = score
        scored = sorted(((self.store.node(i), sc) for i, sc in best.items() if sc >= 0.5),
                        key=lambda x: -x[1])
        if scored and scored[0][1] >= MATCH:
            return scored[0][0], []
        new_tokens = tokens(name)
        if len(new_tokens) == 1:
            containing = [c for c, s in scored if new_tokens[0] in tokens(c["title"])]
            if len(containing) == 1:
                return containing[0], []
        return None, [(c, s) for c, s in scored if s >= SUGGEST]


class MemoryIngestor:
    def __init__(self, store: MemoryStore) -> None:
        self.store = store
        self.resolver = EntityResolver(store)

    def apply(self, ex: Extraction, *, source_message_id: str | None, conversation_id: str | None,
              min_confidence: float, status: str = "active", actor: str = "ai",
              space_id: str | None = None) -> IngestResult:
        """Grava a extração. Numa conversa de um espaço, as informações ficam nesse espaço e as pessoas,
        empresas e projetos citados passam a fazer parte dele."""
        res = IngestResult()
        if ex.empty:
            return res
        self._space_id = space_id
        with transaction(self.store.conn):
            by_name: dict[str, str] = {}
            for e in ex.entidades:
                nid = self._entity(e.nome, ENTITY_TYPES_PT[e.tipo], e.descricao, actor, res)
                by_name[normalize(e.nome)] = nid
                if conversation_id:
                    self._mention(nid, conversation_id, source_message_id)
                if space_id and ENTITY_TYPES_PT[e.tipo] in SPACE_MEMBER_TYPES and nid != space_id:
                    edge = self.store.add_edge(nid, space_id, "in_space", actor=actor,
                                               props={"source_message_id": source_message_id})
                    if edge["new"]:
                        res.edges_created.append(edge["id"])

            def lookup(name: str, default_type: str = "topic") -> str | None:
                key = normalize(name)
                if not key or key in SELF_NAMES:
                    return None
                if key in by_name:
                    return by_name[key]
                for k, v in by_name.items():    # "Deivis" citado como "Deivis Souza" nas entidades
                    if name_similarity(key, k) >= MATCH:
                        return v
                nid = self._entity(name, default_type, "", actor, res)
                by_name[key] = nid
                return nid

            for f in ex.fatos:
                if f.confianca < min_confidence:
                    res.skipped_low_confidence += 1
                    continue
                subject = lookup(f.sujeito, "person") if f.sujeito else None
                self._fact(f.texto, FACT_KINDS_PT[f.tipo], subject, f.chave or None, f.confianca,
                           f.data or None, source_message_id, status, actor, res)

            for r in ex.relacoes:
                a, b = lookup(r.origem), lookup(r.destino)
                if not a or not b or a == b:
                    continue
                edge = self.store.add_edge(a, b, RELATIONS_PT[r.relacao], actor=actor,
                                           props={"source_message_id": source_message_id})
                if edge["new"]:
                    res.edges_created.append(edge["id"])
        return res

    # ------------------------------------------------------------------ partes
    def _entity(self, name: str, type_: str, description: str, actor: str, res: IngestResult) -> str:
        found, similar = self.resolver.resolve(name, type_)
        if found:
            if normalize(name) not in {normalize(a) for a in self.store.aliases(found["id"])}:
                self.store.add_alias(found["id"], name, actor=actor)
            if description and not found["summary"] and "summary" not in found["locked_fields"]:
                self.store.update_node(found["id"], {"summary": description}, actor=actor)
            if found["id"] not in res.entities_matched:
                res.entities_matched.append(found["id"])
            return found["id"]
        node = self.store.create_entity(type_, name, description or None, actor=actor)
        res.entities_created.append(node["id"])
        for cand, score in similar[:3]:
            self.store.suggest_merge(node["id"], cand["id"], round(score, 3),
                                     f"Nomes parecidos: “{name}” e “{cand['title']}”")
            res.merge_suggestions += 1
        return node["id"]

    def _mention(self, entity_id: str, conversation_id: str, message_id: str | None) -> None:
        exists = self.store.conn.execute(
            "SELECT 1 FROM edge WHERE src_id=? AND dst_id=? AND rel_type='mentioned_in' AND deleted_at IS NULL",
            (entity_id, conversation_id)).fetchone()
        if not exists and self.store.conn.execute("SELECT 1 FROM node WHERE id=?", (conversation_id,)).fetchone():
            self.store.add_edge(entity_id, conversation_id, "mentioned_in", actor="ai",
                                props={"source_message_id": message_id})

    def _fact(self, text: str, kind: str, subject: str | None, key: str | None, confidence: float,
              event_date: str | None, source: str | None, status: str, actor: str, res: IngestResult) -> None:
        existing = self._active_facts(subject)
        for f in existing:
            if same_fact(f["text"], text):
                richer = len(tokens(text)) > len(tokens(f["text"]))
                editable = not f["verified"] and "text" not in f["locked_fields"] and f["status"] == "active"
                if richer and editable and actor == "ai":
                    self.store.update_memory(f["id"], {"text": text}, actor="ai")  # versão mais completa
                    res.facts_updated.append([f["id"], f["text"]])
                self.store.reinforce(f["id"], confidence)
                res.facts_reinforced.append(f["id"])
                return
        supersedes = None
        if key:
            same_key = [f for f in existing if f["attribute"] == key and f["status"] == "active"]
            if same_key:
                old = same_key[0]
                if old["verified"] or "text" in old["locked_fields"]:
                    status = "suggested"   # o usuário confirmou o valor atual: só sugerir a mudança
                elif status == "active":
                    supersedes = old["id"]
        item = self.store.create_memory(kind, text, subject_id=subject, actor=actor, attribute=key,
                                        confidence=confidence, status=status, supersedes_id=supersedes,
                                        source_message_id=source, event_date=event_date,
                                        space_id=getattr(self, "_space_id", None))
        res.facts_created.append(item["id"])
        if supersedes:
            res.facts_superseded.append(supersedes)
        if status == "suggested":
            res.facts_suggested.append(item["id"])

    def _active_facts(self, subject: str | None) -> list[dict[str, Any]]:
        if subject:
            return self.store.memories_of(subject)
        rows = self.store.conn.execute(
            "SELECT m.node_id FROM memory_item m JOIN node n ON n.id=m.node_id WHERE m.subject_id IS NULL "
            "AND n.deleted_at IS NULL AND m.status IN ('active','suggested') ORDER BY n.created_at DESC LIMIT 300")
        return [self.store.memory(r[0]) for r in rows]
