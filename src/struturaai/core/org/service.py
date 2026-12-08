"""Serviço da organização: liga espaços à memória (isolamento por espaço, sugestões de espaço) e avisa a
interface quando algo muda."""

from __future__ import annotations

import logging
import re
import sqlite3
from typing import Any

from struturaai.core.events import EventBus
from struturaai.core.memory.search import Scope
from struturaai.core.memory.service import MemoryService
from struturaai.core.memory.text import normalize
from struturaai.core.org.store import OrgStore

log = logging.getLogger(__name__)

# "em todos os meus espaços", "em todos os clientes", "em qualquer espaço", "de forma geral"...
_CROSS = re.compile(
    r"\b(em |de |nos |por )?(todos|todas) (os |as )?(meus |minhas )?(espacos|clientes|setores|projetos|empresas)\b"
    r"|\bqualquer espaco\b|\btodos os lugares\b|\bbusca transversal\b|\bfora deste espaco\b|\boutros espacos\b")


def is_cross_space(text: str) -> bool:
    """O usuário pediu explicitamente para consultar além do espaço atual."""
    return bool(_CROSS.search(normalize(text)))


class OrgService:
    def __init__(self, conn: sqlite3.Connection, bus: EventBus, memory: MemoryService) -> None:
        self.conn = conn
        self.bus = bus
        self.memory = memory
        self.store = OrgStore(memory.store)
        memory.scope_resolver = self.scope_for
        memory.ingest_hooks.append(self._after_ingest)
        memory.profile_hooks.append(self.profile)

    def changed(self, reason: str, **extra: Any) -> None:
        self.bus.emit("org.changed", {"reason": reason, "stats": self.store.stats(), **extra})

    # ------------------------------------------------------------------ isolamento
    def scope(self, space_id: str) -> Scope:
        title = self.conn.execute("SELECT title FROM node WHERE id=?", (space_id,)).fetchone()
        return Scope(space_id, self.store.scope_ids(space_id), title[0] if title else "")

    def scope_for(self, conversation_id: str | None, text: str) -> Scope | None:
        space_id = self.memory.space_of_conversation(conversation_id)
        if not space_id or is_cross_space(text):
            return None
        return self.scope(space_id)

    # ------------------------------------------------------------------ depois da extração automática
    def _after_ingest(self, extraction: Any, result: Any, space_id: str | None) -> None:
        """Projeto ou cliente novo citado na conversa: sugere criar um espaço (o usuário decide)."""
        if not result.entities_created:
            return
        clients = set()
        for r in extraction.relacoes:
            if r.relacao == "cliente_de":
                clients.add(normalize(r.origem))
        for e in extraction.entidades:
            if "cliente" in normalize(e.descricao):
                clients.add(normalize(e.nome))
        for f in extraction.fatos:
            if "cliente" in normalize(f.texto) and f.sujeito:
                clients.add(normalize(f.sujeito))
        own_entity = None
        if space_id:
            row = self.conn.execute("SELECT entity_id FROM space WHERE node_id=?", (space_id,)).fetchone()
            own_entity = row[0] if row else None
        made = 0
        for nid in result.entities_created:
            row = self.conn.execute("SELECT type, title FROM node WHERE id=? AND deleted_at IS NULL", (nid,)).fetchone()
            if row is None or nid == own_entity:
                continue
            if row["type"] == "project":
                made += self.store.suggest_space(nid, "project", "Projeto novo citado numa conversa")
            elif row["type"] == "organization" and normalize(row["title"]) in clients:
                made += self.store.suggest_space(nid, "client", "Cliente novo citado numa conversa")
        if made:
            self.changed("suggestions")

    # ------------------------------------------------------------------ ficha completa para a IA
    def profile(self, node_id: str) -> dict[str, Any]:
        node = self.conn.execute("SELECT type FROM node WHERE id=?", (node_id,)).fetchone()
        if node is None:
            return {}
        out: dict[str, Any] = {}
        if node["type"] in ("person", "organization"):
            extra = self.store._entity_extra({"id": node_id, "type": node["type"]})
            out["contatos"] = [f"{c['kind_label']}: {c['value']}" + (" (principal)" if c["is_primary"] else "")
                               for c in self.store.contact_points(node_id)]
            if extra.get("category"):
                out["categoria"] = extra["category"]
            if extra.get("is_client"):
                out["cliente"] = True
            fields = {f["label"]: f["value"] for f in self.store.field_values(node_id) if f["value"] is not None}
            if fields:
                out["campos"] = fields
        if node["type"] == "project":
            p = self.store.project(node_id)
            out["projeto"] = {"status": p["stage_label"], "prioridade": p["priority_label"],
                              "inicio": p["start_date"], "prazo": p["due_date"], "cliente": p["client_title"],
                              "responsaveis": [r["title"] for r in p["responsibles"]], "atrasado": p["overdue"]}
        else:
            out["projetos"] = [{"nome": p["title"], "status": p["stage_label"], "prazo": p["due_date"]}
                               for p in self.store.projects_of(node_id)][:15]
        out["espacos"] = [s["title"] for s in self.store.spaces_of(node_id)]
        pend = self.conn.execute(
            "SELECT m.text, m.kind, m.event_date FROM memory_item m JOIN node n ON n.id=m.node_id "
            "AND n.deleted_at IS NULL WHERE m.subject_id=? AND m.status='active' AND m.kind IN ('task','event') "
            "ORDER BY COALESCE(m.event_date, '9999'), n.created_at DESC LIMIT 20", (node_id,)).fetchall()
        out["pendencias"] = [r["text"] + (f" (data: {r['event_date']})" if r["event_date"] else "") for r in pend]
        return out
