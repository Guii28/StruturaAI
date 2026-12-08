"""Core do StruturaAI: dono do banco, da IA e das regras. Expõe tudo à interface via RPC."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from struturaai import __version__
from struturaai.core.ai.permissions import PermissionService
from struturaai.core.ai.router import Router
from struturaai.core.ai.tools import (
    calendar_tools,
    content_tools,
    conversation_tools,
    document_tools,
    memory_tools,
    org_tools,
    research_tools,
    system_tools,
    task_tools,
    windows_tools,
)
from struturaai.core.ai.tools.base import ToolContext, ToolError, ToolExecutor, ToolRegistry
from struturaai.core.content import rpc as content_rpc
from struturaai.core.content.store import ContentStore
from struturaai.core.db.backup import BackupError, create_backup, list_backups, rotate_backups
from struturaai.core.db.connection import open_database
from struturaai.core.db.migrate import current_version, migrate
from struturaai.core.documents import rpc as documents_rpc
from struturaai.core.documents import windows_ocr
from struturaai.core.documents.service import DocumentService
from struturaai.core.events import EventBus
from struturaai.core.memory import rpc as memory_rpc
from struturaai.core.memory.service import MemoryService
from struturaai.core.org import rpc as org_rpc
from struturaai.core.org.service import OrgService
from struturaai.core.overview import OverviewService
from struturaai.core.repositories.ai_profiles import AiProfileRepository
from struturaai.core.repositories.conversations import ConversationRepository, NotFoundError
from struturaai.core.repositories.operations import OperationRepository
from struturaai.core.repositories.settings import SettingsRepository
from struturaai.core.research.service import ResearchService
from struturaai.core.rpc import RpcServer
from struturaai.core.services.ai_manager import AiManager
from struturaai.core.services.chat_service import ChatService
from struturaai.core.services.jobs import JobQueue
from struturaai.core.services.ollama_service import OllamaService
from struturaai.core.tasks import rpc as productivity_rpc
from struturaai.core.tasks.service import ProductivityService
from struturaai.core.updates import rpc as updates_rpc
from struturaai.core.updates.service import UpdateService
from struturaai.core.voice import rpc as voice_rpc
from struturaai.core.voice.service import VoiceService
from struturaai.shared.ipc import protocol as p
from struturaai.shared.paths import DataPaths

log = logging.getLogger(__name__)

AUTO_BACKUP_EVERY = timedelta(hours=24)


def _require(params: dict[str, Any], key: str, kind: type = str) -> Any:
    value = params.get(key)
    if not isinstance(value, kind) or (kind is str and not value):
        raise p.RpcError(p.INVALID_PARAMS, f"Parâmetro obrigatório ausente ou inválido: {key}")
    return value


class CoreApp:
    def __init__(self, paths: DataPaths, pipe: str, authkey: bytes) -> None:
        self.paths = paths.ensure()
        self.pipe = pipe
        self.authkey = authkey
        self.bus = EventBus()
        self.started_at = time.time()
        self._stop = asyncio.Event()
        self._tasks: list[asyncio.Task] = []

    # ------------------------------------------------------------------ ciclo de vida
    async def run(self) -> None:
        loop = asyncio.get_running_loop()
        self.db = open_database(self.paths.database)
        applied = migrate(self.db, self.paths.backups)
        if applied:
            log.info("migrações aplicadas: %s", applied)
        self.settings = SettingsRepository(self.db)
        self.conversations = ConversationRepository(self.db)
        fixed = self.conversations.mark_interrupted_streams()
        if fixed:
            log.info("%d respostas interrompidas por queda foram marcadas como canceladas", fixed)
        self.operations = OperationRepository(self.db)
        expired = self.operations.expire_pending()
        if expired:
            log.info("%d confirmações pendentes expiraram (reinício)", expired)
        cfg = self.settings.get_all()
        self.ollama = OllamaService(self.bus, cfg["ollama.base_url"], cfg["ollama.request_timeout_s"])
        self.ai = AiManager(AiProfileRepository(self.db), self.settings, self.ollama)
        self.permissions = PermissionService(self.db)
        self.tools = ToolRegistry()
        self.executor = ToolExecutor(self.tools, self.permissions, self.operations, self.bus)
        self.router = Router(self.ai, self.settings)
        self.jobs = JobQueue(self.db, self.bus, busy=lambda: bool(self.chat.active_streams))
        self.memory = MemoryService(self.db, self.bus, self.settings, self.ollama, self.ai, self.permissions,
                                    self.operations, self.conversations, self.jobs)
        self.documents = DocumentService(self.db, self.bus, self.settings, self.memory.store, self.memory.vectors,
                                         self.jobs, self.permissions, self.paths.root,
                                         ocr=windows_ocr.create())
        self.documents.scope_resolver = self.memory.scope_for
        self.research = ResearchService(self.settings, self.memory, self.documents.sources)
        self.chat = ChatService(self.bus, self.conversations, self.settings, self.ollama, self.ai,
                                self.router, self.executor, self.memory,
                                self.documents, self.research)
        conversation_tools.register(self.tools, self.conversations, self.bus, self.chat.is_streaming)
        system_tools.register(self.tools, self.ai, self.ollama)
        memory_tools.register(self.tools, self.memory)
        self.memory.register_tools(self.tools)
        self.org = OrgService(self.db, self.bus, self.memory)
        org_tools.register(self.tools, self.org)
        self.voice = VoiceService(self.bus, self.settings, self.paths)
        # atualizações assinadas (Fase 10): backup do banco antes de instalar
        self.updates = UpdateService(self.settings, self.paths, self.bus, __version__,
                                     lambda reason: create_backup(self.db, self.paths.backups, reason))
        # Produtividade (Fase 5): tarefas, agenda, lembretes e Google Agenda
        self.productivity = ProductivityService(
            self.db, self.bus, self.settings, self.memory,
            has_listener=lambda: self.server.connection_count > 0)
        task_tools.register(self.tools, self.productivity)
        calendar_tools.register(self.tools, self.productivity)
        self.content = ContentStore(self.memory.store)
        self.overview = OverviewService(self.db, self.productivity, self.org, self.content)
        content_tools.register(self.tools, self.content, self._content_changed, self.memory.scope_for)
        document_tools.register(self.tools, self.documents)
        # ações no Windows (Fase 9): só dentro das pastas autorizadas, com permissão e desfazer
        windows_tools.register(self.tools, lambda: [r["path"] for r in self.documents.roots()])
        research_tools.register(self.tools, self.research, self.bus)

        self.server = RpcServer(self.pipe, self.authkey, loop, self.bus)
        self._register_handlers()
        self.server.start()
        self.ollama.start()
        self.jobs.start()
        self.productivity.start()
        self.documents.start()
        self._tasks.append(loop.create_task(self._auto_backup_loop()))
        self.bus.emit("core.ready", {"version": __version__})
        log.info("Core pronto (pid %d)", os.getpid())
        await self._stop.wait()
        await self._shutdown()

    def request_stop(self) -> None:
        self._stop.set()

    async def _shutdown(self) -> None:
        log.info("encerrando Core")
        await self.chat.cancel_all()
        await self.voice.close()
        await self.documents.stop()
        await self.jobs.stop()
        await self.productivity.stop()
        for t in self._tasks:
            t.cancel()
        await self.ollama.stop()
        self.server.stop()
        try:
            self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            self.db.close()

    async def _auto_backup_loop(self) -> None:
        while True:
            try:
                cfg = self.settings.get_all()
                if cfg["backup.auto_enabled"]:
                    autos = [b for b in list_backups(self.paths.backups) if b.reason == "auto"]
                    if not autos or datetime.now(UTC) - autos[0].created_at >= AUTO_BACKUP_EVERY:
                        await asyncio.sleep(30)  # não disputa com a inicialização
                        info = create_backup(self.db, self.paths.backups, "auto")
                        rotate_backups(self.paths.backups, "auto", cfg["backup.auto_keep"])
                        self.bus.emit("backup.created", info.to_dict())
            except Exception:  # noqa: BLE001
                log.exception("falha no backup automático")
            await asyncio.sleep(3600)

    # ------------------------------------------------------------------ RPC
    def _register_handlers(self) -> None:
        r = self.server.register
        r("system.ping", self._ping)
        r("system.info", self._info)
        r("system.shutdown", self._shutdown_rpc)
        r("events.since", self._events_since)
        r("settings.get", self._settings_get)
        r("settings.set", self._settings_set)
        r("ollama.status", self._ollama_status)
        r("ollama.refresh", self._ollama_refresh)
        r("ollama.test", self._ollama_test)
        r("ollama.show", self._ollama_show)
        r("ollama.unload", self._ollama_unload)
        r("conversations.list", self._conv_list)
        r("conversations.create", self._conv_create)
        r("conversations.rename", self._conv_rename)
        r("conversations.set_space", self._conv_set_space)
        r("conversations.delete", self._conv_delete)
        r("conversations.messages", self._conv_messages)
        r("conversations.search", self._conv_search)
        r("chat.send", self.chat.send)
        r("chat.cancel", self.chat.cancel)
        r("ai.functions", self._ai_functions)
        r("ai.profile.update", self._ai_profile_update)
        r("ai.profile.reset", self._ai_profile_reset)
        r("ai.test", self._ai_test)
        r("ai.route", self._ai_route)
        r("permissions.list", self._perm_list)
        r("permissions.set", self._perm_set)
        r("permissions.reset", self._perm_reset)
        r("actions.list", self._actions_list)
        r("actions.pending", self._actions_pending)
        r("actions.decide", self._actions_decide)
        r("actions.undo", self._actions_undo)
        r("jobs.stats", self._jobs_stats)
        r("overview.get", self._overview_get)
        r("search.global", self._search_global)
        memory_rpc.register(self.server, self.memory, self._user_action)
        org_rpc.register(self.server, self.org, self._user_action)
        voice_rpc.register(self.server, self.voice)
        updates_rpc.register(self.server, self.updates)
        productivity_rpc.register(self.server, self.productivity, self._user_action)
        content_rpc.register(self.server, self.content, self._content_changed, self._user_action)
        documents_rpc.register(self.server, self.documents, self._user_action)
        r("research.status", self._research_status)
        r("backup.create", self._backup_create)
        r("backup.list", self._backup_list)

    def _content_changed(self, reason: str) -> None:
        self.bus.emit("content.changed", {"reason": reason})
        self.memory.changed("content")
        self.jobs.wake()

    async def _overview_get(self, _: dict) -> dict:
        return self.overview.get()

    async def _search_global(self, params: dict) -> dict:
        types = params.get("types")
        return self.overview.search(str(params.get("query", "")), limit=int(params.get("limit", 40)),
                                    types=list(types) if isinstance(types, list) and types else None)

    async def _ping(self, _: dict) -> dict:
        return {"pong": True, "pid": os.getpid()}

    async def _info(self, _: dict) -> dict:
        return {
            "version": __version__,
            "pid": os.getpid(),
            "data_dir": str(self.paths.root),
            "database": str(self.paths.database),
            "schema_version": current_version(self.db),
            "uptime_s": int(time.time() - self.started_at),
            "event_seq": self.bus.seq,
        }

    async def _shutdown_rpc(self, _: dict) -> dict:
        asyncio.get_running_loop().call_later(0.1, self.request_stop)
        return {"ok": True}

    async def _events_since(self, params: dict) -> dict:
        events, complete = self.bus.since(int(params.get("seq", 0)))
        return {"events": events, "complete": complete, "seq": self.bus.seq}

    async def _settings_get(self, _: dict) -> dict:
        return self.settings.get_all()

    async def _settings_set(self, params: dict) -> dict:
        changes = _require(params, "values", dict)
        try:
            saved = self.settings.set_many(changes)
        except KeyError as exc:
            raise p.RpcError(p.INVALID_PARAMS, f"Configuração desconhecida: {exc.args[0]}") from exc
        except ValueError as exc:
            raise p.RpcError(p.INVALID_PARAMS, str(exc)) from exc
        if "ollama.base_url" in saved or "ollama.request_timeout_s" in saved:
            cfg = self.settings.get_all()
            await self.ollama.set_base_url(cfg["ollama.base_url"], cfg["ollama.request_timeout_s"])
        if any(k.startswith("memory.") for k in saved):
            self.jobs.wake()
        all_values = self.settings.get_all()
        self.bus.emit("settings.changed", {"values": all_values, "changed": list(saved)})
        return all_values

    async def _ollama_status(self, _: dict) -> dict:
        return {"status": self.ollama.status(), "models": self.ollama.models, "running": self.ollama.running}

    async def _ollama_refresh(self, _: dict) -> dict:
        return await self.ollama.refresh()

    async def _ollama_test(self, params: dict) -> dict:
        """Testa um endereço sem salvá-lo."""
        from struturaai.core.ai.ollama.client import OllamaClient, OllamaError

        url = _require(params, "url").strip().rstrip("/")
        client = OllamaClient(url, 10)
        try:
            version = await client.version()
            count = len(await client.list_models())
            return {"ok": True, "version": version, "model_count": count}
        except OllamaError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001 - URL malformada etc.
            return {"ok": False, "error": f"Endereço inválido ({type(exc).__name__})"}
        finally:
            await client.aclose()

    async def _ollama_show(self, params: dict) -> dict:
        from struturaai.core.ai.ollama.client import OllamaError

        try:
            return await self.ollama.client.show(_require(params, "model"))
        except OllamaError as exc:
            raise p.RpcError(p.OLLAMA_ERROR, str(exc)) from exc

    async def _ollama_unload(self, params: dict) -> dict:
        from struturaai.core.ai.ollama.client import OllamaError

        try:
            await self.ollama.client.unload(_require(params, "model"))
        except OllamaError as exc:
            raise p.RpcError(p.OLLAMA_ERROR, str(exc)) from exc
        await self.ollama.refresh()
        return {"ok": True}

    async def _conv_list(self, params: dict) -> list:
        return self.conversations.list(space_id=(params or {}).get("space_id") or None)

    async def _conv_create(self, params: dict) -> dict:
        try:
            conv = self.conversations.create(str(params.get("title") or "Nova conversa"),
                                             space_id=params.get("space_id") or None)
        except NotFoundError as exc:
            raise p.RpcError(p.NOT_FOUND, "Espaço não encontrado") from exc
        self.bus.emit("conversation.changed", {"conversation": conv})
        return conv

    async def _conv_set_space(self, params: dict) -> dict:
        try:
            conv = self.conversations.set_space(_require(params, "id"), params.get("space_id") or None)
        except NotFoundError as exc:
            raise p.RpcError(p.NOT_FOUND, "Conversa ou espaço não encontrado") from exc
        self.bus.emit("conversation.changed", {"conversation": conv})
        return conv

    async def _user_action(self, tool: str, args: dict) -> dict:
        """Ação feita pelo usuário na interface: registrada na auditoria e, quando possível, desfazível."""
        rec = await self.executor.execute(tool, args, ToolContext(requested_by="user"))
        if rec.status != "done":
            code = p.NOT_FOUND if rec.error and "não encontrada" in rec.error else p.INVALID_PARAMS
            raise p.RpcError(code, rec.error or "Ação não realizada")
        return {**rec.result, "operation_id": rec.operation_id}

    async def _conv_rename(self, params: dict) -> dict:
        title = str(params.get("title", "")).strip()
        if not title:
            raise p.RpcError(p.INVALID_PARAMS, "o título não pode ficar vazio")
        await self._user_action("renomear_conversa", {"conversa_id": _require(params, "id"), "titulo": title})
        return self.conversations.get(params["id"])

    async def _conv_delete(self, params: dict) -> dict:
        cid = _require(params, "id")
        for sid in self.chat.active_streams:
            if sid.startswith(f"{cid}:"):
                await self.chat.cancel({"stream_id": sid})
        return {"ok": True, **await self._user_action("excluir_conversa", {"conversa_id": cid})}

    # ------------------------------------------------------------------ Gerenciador de Inteligência
    async def _ai_functions(self, _: dict) -> list:
        return self.ai.describe()

    async def _ai_profile_update(self, params: dict) -> dict:
        try:
            self.ai.profiles.update(_require(params, "function"), _require(params, "values", dict))
        except KeyError as exc:
            raise p.RpcError(p.INVALID_PARAMS, f"Função desconhecida: {exc.args[0]}") from exc
        except ValueError as exc:
            raise p.RpcError(p.INVALID_PARAMS, str(exc)) from exc
        self.bus.emit("ai.profiles.changed", {})
        return {"functions": self.ai.describe()}

    async def _ai_profile_reset(self, params: dict) -> dict:
        try:
            self.ai.profiles.reset(_require(params, "function"))
        except KeyError as exc:
            raise p.RpcError(p.INVALID_PARAMS, "Função desconhecida") from exc
        self.bus.emit("ai.profiles.changed", {})
        return {"functions": self.ai.describe()}

    async def _ai_test(self, params: dict) -> dict:
        fn = _require(params, "function")
        try:
            result = await self.ai.test(fn)
        except KeyError as exc:
            raise p.RpcError(p.INVALID_PARAMS, "Função desconhecida") from exc
        self.bus.emit("ai.profiles.changed", {})
        return result

    async def _ai_route(self, params: dict) -> dict:
        """Mostra qual função o roteador escolheria (usado nos testes e no diagnóstico)."""
        return (await self.router.route(_require(params, "text"))).to_dict()

    async def _perm_list(self, _: dict) -> list:
        return self.permissions.describe(self.tools.categories())

    async def _perm_set(self, params: dict) -> list:
        try:
            self.permissions.set_mode(_require(params, "category"), _require(params, "mode"))
        except (KeyError, ValueError) as exc:
            raise p.RpcError(p.INVALID_PARAMS, "Categoria ou modo inválido") from exc
        result = self.permissions.describe(self.tools.categories())
        self.bus.emit("permissions.changed", {"items": result})
        return result

    async def _perm_reset(self, _: dict) -> list:
        self.permissions.reset()
        result = self.permissions.describe(self.tools.categories())
        self.bus.emit("permissions.changed", {"items": result})
        return result

    async def _actions_list(self, params: dict) -> list:
        return self.operations.list(int(params.get("limit", 100)), params.get("before"))

    async def _actions_pending(self, _: dict) -> list:
        return [self.operations.get(oid) for oid in self.executor.pending_ids]

    async def _actions_decide(self, params: dict) -> dict:
        ok = self.executor.decide(_require(params, "operation_id"), bool(params.get("approve")))
        return {"ok": ok}

    async def _actions_undo(self, params: dict) -> dict:
        try:
            return await self.executor.undo(_require(params, "operation_id"))
        except KeyError as exc:
            raise p.RpcError(p.NOT_FOUND, "Ação não encontrada") from exc
        except (ToolError, NotFoundError) as exc:
            raise p.RpcError(p.APP_ERROR, str(exc) or "Não foi possível desfazer") from exc

    async def _conv_messages(self, params: dict) -> list:
        try:
            return self.conversations.messages(_require(params, "id"))
        except NotFoundError as exc:
            raise p.RpcError(p.NOT_FOUND, "Conversa não encontrada") from exc

    async def _conv_search(self, params: dict) -> list:
        return self.conversations.search(str(params.get("query", "")))

    async def _research_status(self, _: dict) -> dict:
        return self.research.status()

    async def _jobs_stats(self, _: dict) -> dict:
        return {**self.jobs.stats(), "paused": self.jobs.paused, "current": self.jobs.current}

    async def _backup_create(self, _: dict) -> dict:
        try:
            info = create_backup(self.db, self.paths.backups, "manual")
        except BackupError as exc:
            raise p.RpcError(p.APP_ERROR, str(exc)) from exc
        self.bus.emit("backup.created", info.to_dict())
        return info.to_dict()

    async def _backup_list(self, _: dict) -> list:
        return [b.to_dict() for b in list_backups(self.paths.backups)]
