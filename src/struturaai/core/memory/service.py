"""Serviço de memória: liga extração, gravação, vetores, busca e o chat.

- Depois de cada resposta, a mensagem do usuário entra na fila de extração (segundo plano).
- A extração respeita a central de permissões (categoria "Salvar memórias"):
  Permitido → grava; Confirmar → grava como sugestão para revisão; Bloqueado → não grava.
- Cada extração gravada vira uma ação no histórico, que pode ser desfeita.
- Com a fila vazia, a manutenção gera os vetores que faltam e procura entidades duplicadas
  por significado (vira sugestão de mesclagem, nunca mesclagem automática).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
import sqlite3
from typing import Any

from struturaai.core.ai.permissions import PermissionService
from struturaai.core.ai.tools.base import ToolRegistry, ToolSpec
from struturaai.core.db.connection import transaction
from struturaai.core.events import EventBus
from struturaai.core.memory.extractor import MemoryExtractor, worth_extracting
from struturaai.core.memory.ingest import MemoryIngestor
from struturaai.core.memory.search import Hit, HybridSearch, Scope
from struturaai.core.memory.store import TYPE_LABELS, MemoryStore
from struturaai.core.memory.text import name_similarity, short_title
from struturaai.core.memory.vectors import EmbeddingService
from struturaai.core.repositories.conversations import ConversationRepository, NotFoundError
from struturaai.core.repositories.operations import OperationRepository
from struturaai.core.repositories.settings import SettingsRepository
from struturaai.core.services.ai_manager import AiManager, NoModelError
from struturaai.core.services.jobs import JobQueue, RetryLater
from struturaai.core.services.ollama_service import OllamaService

log = logging.getLogger(__name__)

AUTO_TOOL = "memoria_automatica"
SEMANTIC_DUP = 0.92


class MemoryService:
    def __init__(self, conn: sqlite3.Connection, bus: EventBus, settings: SettingsRepository,
                 ollama: OllamaService, ai: AiManager, permissions: PermissionService,
                 operations: OperationRepository, conversations: ConversationRepository,
                 jobs: JobQueue) -> None:
        self.conn = conn
        self.bus = bus
        self.settings = settings
        self.permissions = permissions
        self.operations = operations
        self.conversations = conversations
        self.jobs = jobs
        self.store = MemoryStore(conn)
        self.vectors = EmbeddingService(conn, settings, ollama)
        self.search = HybridSearch(self.store, self.vectors)
        # complementos de outros módulos (Fase 4: espaços)
        self.ingest_hooks: list[Callable[[Any, Any, str | None], None]] = []
        self.scope_resolver: Callable[[str | None, str], Scope | None] | None = None
        # campos extras na ficha de um cadastro (contatos, projetos, pendências...)
        self.profile_hooks: list[Callable[[str], dict[str, Any]]] = []
        self.extractor = MemoryExtractor(ai, ollama)
        self.ingestor = MemoryIngestor(self.store)
        self._dup_checked: set[str] = set()
        jobs.register("extract_memory", self._job_extract)
        jobs.on_idle(self._maintenance)

    def register_tools(self, registry: ToolRegistry) -> None:
        async def _noop(ctx, args):  # noqa: ANN001 - nunca chamada (só desfazer)
            raise NotImplementedError

        async def _undo(payload: dict[str, Any]) -> None:
            self.store.revert_ingest(payload)
            self.changed("undo")

        from pydantic import BaseModel

        class _Args(BaseModel):
            pass

        registry.register(ToolSpec(AUTO_TOOL, "Memória salva automaticamente a partir da conversa", _Args,
                                   "salvar_memoria", "write", _noop, lambda a: "Salvar memória da conversa",
                                   undo=_undo, hidden=True))

    def changed(self, reason: str, **extra: Any) -> None:
        self.bus.emit("memory.changed", {"reason": reason, "stats": self.store.stats(), **extra})

    # ------------------------------------------------------------------ extração automática
    def after_turn(self, user_message_id: str) -> None:
        cfg = self.settings.get_all()
        if not cfg["memory.auto_extract"] or self.permissions.mode("salvar_memoria") == "block":
            return
        self.jobs.enqueue("extract_memory", {"message_id": user_message_id}, priority=50)

    async def _job_extract(self, payload: dict[str, Any]) -> None:
        mid = payload["message_id"]
        row = self.conn.execute("SELECT m.*, c.node_id AS cid FROM message m JOIN conversation c "
                                "ON c.node_id=m.conversation_id WHERE m.id=?", (mid,)).fetchone()
        if row is None or row["role"] != "user" or row["memory_status"] in ("done", "skipped"):
            return
        mode = self.permissions.mode("salvar_memoria")
        if mode == "block" or not worth_extracting(row["content"]):
            self._mark(mid, "skipped")
            return
        prev = self.conn.execute(
            "SELECT content FROM message WHERE conversation_id=? AND role='assistant' AND created_at<? "
            "AND status='complete' ORDER BY created_at DESC LIMIT 1", (row["conversation_id"], row["created_at"])
        ).fetchone()
        try:
            extraction, model = await self.extractor.extract(row["content"], prev[0] if prev else None)
        except NoModelError as exc:
            raise RetryLater(str(exc)) from exc
        cfg = self.settings.get_all()
        status = "suggested" if mode == "confirm" else "active"
        space = self.conn.execute("SELECT n.space_id FROM node n JOIN node s ON s.id=n.space_id "
                                  "AND s.deleted_at IS NULL WHERE n.id=?", (row["cid"],)).fetchone()
        result = self.ingestor.apply(extraction, source_message_id=mid, conversation_id=row["cid"],
                                     min_confidence=cfg["memory.min_confidence"], status=status,
                                     space_id=space[0] if space else None)
        self._mark(mid, "done")
        for hook in self.ingest_hooks:
            try:
                hook(extraction, result, space[0] if space else None)
            except Exception:  # noqa: BLE001 - um módulo nunca derruba a extração
                log.exception("falha num complemento da extração")
        if not result.changed:
            return
        summary = self._summary(result)
        op = self.operations.create(tool=AUTO_TOOL, category="salvar_memoria", label=summary,
                                    args={"mensagem": mid, "modelo": model}, requested_by="ai",
                                    decision="allowed", status="running", conversation_id=row["cid"],
                                    message_id=mid)
        undo = {**result.to_dict(), "source_message_id": mid}
        op = self.operations.finish(op["id"], status="done", result=result.to_dict(), undo_payload=undo)
        self.bus.emit("action.recorded", {"operation": op})
        self.changed("extracted", conversation_id=row["cid"], summary=summary)
        self.jobs.wake()

    def _summary(self, r: Any) -> str:
        parts = []
        if r.facts_created:
            n = len(r.facts_created)
            parts.append(f"{n} informaç{'ão' if n == 1 else 'ões'}")
        if r.entities_created:
            names = [self.store.node(i, include_deleted=True)["title"] for i in r.entities_created[:3]]
            parts.append("novo cadastro: " + ", ".join(names))
        if r.edges_created:
            parts.append(f"{len(r.edges_created)} relação(ões)")
        if r.facts_reinforced and not parts:
            parts.append("informações já conhecidas confirmadas")
        if r.facts_suggested:
            parts.append(f"{len(r.facts_suggested)} para revisar")
        return "Memória: " + "; ".join(parts)

    def _mark(self, mid: str, status: str) -> None:
        with transaction(self.conn):
            self.conn.execute("UPDATE message SET memory_status=? WHERE id=?", (status, mid))

    # ------------------------------------------------------------------ manutenção
    async def _maintenance(self) -> bool:
        if not self.vectors.model():
            return False
        stale = self.vectors.stale(limit=32)
        if stale:
            await self.vectors.index_nodes(stale)
            self.bus.emit("memory.index", self.vectors.status())
            return True
        return self._semantic_duplicates()

    def _semantic_duplicates(self) -> bool:
        rows = self.conn.execute(
            "SELECT id, type, title FROM node WHERE deleted_at IS NULL AND type IN "
            "('person','organization','project','place','topic') ORDER BY created_at DESC LIMIT 200").fetchall()
        found = False
        for r in rows:
            if r["id"] in self._dup_checked:
                continue
            self._dup_checked.add(r["id"])
            for other, sim in self.vectors.similar_to(r["id"], limit=3):
                o = self.conn.execute("SELECT type, title FROM node WHERE id=?", (other,)).fetchone()
                if (o and o["type"] == r["type"] and sim >= SEMANTIC_DUP
                        and name_similarity(r["title"], o["title"]) >= 0.5):
                    self.store.suggest_merge(r["id"], other, round(sim, 3),
                                             f"Descrições muito parecidas: “{r['title']}” e “{o['title']}”")
                    found = True
        if found:
            self.changed("suggestions")
        return False

    # ------------------------------------------------------------------ chat
    def scope_for(self, conversation_id: str | None, text: str) -> Scope | None:
        """Escopo da busca: o espaço da conversa (ou None = tudo)."""
        if self.scope_resolver is None:
            return None
        return self.scope_resolver(conversation_id, text)

    async def context_for(self, text: str, conversation_id: str | None = None,
                          exclude_types: tuple[str, ...] = ()) -> tuple[str, list[Hit]]:
        cfg = self.settings.get_all()
        scope = self.scope_for(conversation_id, text)
        space_line = (f"Você está no espaço “{scope.title}”. Priorize as informações deste espaço e não misture "
                      "com outros clientes ou espaços, a não ser que o usuário peça.") if scope and scope.title else ""
        if not cfg["memory.use_in_chat"] or not worth_extracting(text):
            return space_line, []
        if not self.conn.execute("SELECT 1 FROM memory_item LIMIT 1").fetchone() and                 not self.conn.execute("SELECT 1 FROM node WHERE type IN ('person','organization','project',"
                                      "'place','topic') AND deleted_at IS NULL LIMIT 1").fetchone():
            return space_line, []
        try:
            block, hits = await self.search.context_for(text, limit=cfg["memory.context_items"],
                                                        semantic_min=cfg["memory.semantic_threshold"], scope=scope,
                                                        exclude_types=exclude_types)
            return (block or space_line), hits
        except Exception:  # noqa: BLE001 - a memória nunca impede a resposta
            log.exception("falha ao consultar a memória para o chat")
            return space_line, []

    def space_of_conversation(self, conversation_id: str | None) -> str | None:
        if not conversation_id:
            return None
        r = self.conn.execute("SELECT n.space_id FROM node n JOIN node s ON s.id=n.space_id AND s.deleted_at IS NULL "
                              "WHERE n.id=?", (conversation_id,)).fetchone()
        return r[0] if r else None

    def record_sources(self, message_id: str, hits: list[Hit]) -> list[dict[str, Any]]:
        if not hits:
            return []
        with transaction(self.conn):
            for h in hits:
                self.conn.execute("INSERT OR IGNORE INTO message_source(message_id, source_node_id, score) "
                                  "VALUES (?,?,?)", (message_id, h.id, h.score))
        return self.sources_of(message_id)

    def sources_of(self, message_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT s.source_node_id, s.score, n.type, n.title, n.deleted_at, m.text, m.subject_id, "
            "sub.title AS subject_title FROM message_source s JOIN node n ON n.id=s.source_node_id "
            "LEFT JOIN memory_item m ON m.node_id=n.id LEFT JOIN node sub ON sub.id=m.subject_id "
            "WHERE s.message_id=? ORDER BY s.rowid", (message_id,))
        out = []
        for r in rows:
            if r["type"] == "memory":
                label = short_title(r["text"] or r["title"], 42)
                text = f"Sobre {r['subject_title'] or 'você'}: {r['text']}"
            else:
                label, text = r["title"], TYPE_LABELS.get(r["type"], r["type"])
            out.append({"id": r["source_node_id"], "type": r["type"],
                        "type_label": TYPE_LABELS.get(r["type"], r["type"]), "label": label,
                        "subject": r["subject_title"], "text": text, "deleted": bool(r["deleted_at"])})
        return out

    # ------------------------------------------------------------------ origem
    def provenance(self, node_id: str) -> list[dict[str, Any]]:
        """Mensagens que originaram o item (fato: a própria; entidade: as dos seus fatos e menções)."""
        ids: list[str] = []
        r = self.conn.execute("SELECT source_message_id FROM memory_item WHERE node_id=?", (node_id,)).fetchone()
        if r and r[0]:
            ids.append(r[0])
        for row in self.conn.execute(
                "SELECT m.source_message_id FROM memory_item m JOIN node n ON n.id=m.node_id "
                "WHERE m.subject_id=? AND m.source_message_id IS NOT NULL AND n.deleted_at IS NULL "
                "ORDER BY n.created_at DESC LIMIT 20", (node_id,)):
            ids.append(row[0])
        for row in self.conn.execute(
                "SELECT json_extract(props, '$.source_message_id') FROM edge WHERE (src_id=? OR dst_id=?) "
                "AND deleted_at IS NULL AND json_extract(props, '$.source_message_id') IS NOT NULL LIMIT 20",
                (node_id, node_id)):
            ids.append(row[0])
        out = []
        for mid in dict.fromkeys(ids):
            try:
                m = self.conversations.get_message(mid)
                conv = self.conversations.get(m["conversation_id"], include_deleted=True)
            except NotFoundError:
                continue
            out.append({"message_id": mid, "conversation_id": conv["id"], "conversation_title": conv["title"],
                        "conversation_deleted": bool(self.conn.execute(
                            "SELECT deleted_at FROM node WHERE id=?", (conv["id"],)).fetchone()[0]),
                        "text": m["content"][:400], "created_at": m["created_at"]})
        return out
