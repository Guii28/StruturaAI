"""Core do StruturaAI: dono do banco, da IA e das regras. Expõe tudo à interface via RPC."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from struturaai import __version__
from struturaai.core.db.backup import BackupError, create_backup, list_backups, rotate_backups
from struturaai.core.db.connection import open_database
from struturaai.core.db.migrate import current_version, migrate
from struturaai.core.events import EventBus
from struturaai.core.repositories.conversations import ConversationRepository, NotFoundError
from struturaai.core.repositories.settings import SettingsRepository
from struturaai.core.rpc import RpcServer
from struturaai.core.services.chat_service import ChatService
from struturaai.core.services.ollama_service import OllamaService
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
        cfg = self.settings.get_all()
        self.ollama = OllamaService(self.bus, cfg["ollama.base_url"], cfg["ollama.request_timeout_s"])
        self.chat = ChatService(self.bus, self.conversations, self.settings, self.ollama)

        self.server = RpcServer(self.pipe, self.authkey, loop, self.bus)
        self._register_handlers()
        self.server.start()
        self.ollama.start()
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
        r("conversations.delete", self._conv_delete)
        r("conversations.messages", self._conv_messages)
        r("conversations.search", self._conv_search)
        r("chat.send", self.chat.send)
        r("chat.cancel", self.chat.cancel)
        r("backup.create", self._backup_create)
        r("backup.list", self._backup_list)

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

    async def _conv_list(self, _: dict) -> list:
        return self.conversations.list()

    async def _conv_create(self, params: dict) -> dict:
        conv = self.conversations.create(str(params.get("title") or "Nova conversa"))
        self.bus.emit("conversation.changed", {"conversation": conv})
        return conv

    async def _conv_rename(self, params: dict) -> dict:
        try:
            conv = self.conversations.rename(_require(params, "id"), str(params.get("title", "")))
        except NotFoundError as exc:
            raise p.RpcError(p.NOT_FOUND, "Conversa não encontrada") from exc
        except ValueError as exc:
            raise p.RpcError(p.INVALID_PARAMS, str(exc)) from exc
        self.bus.emit("conversation.changed", {"conversation": conv})
        return conv

    async def _conv_delete(self, params: dict) -> dict:
        cid = _require(params, "id")
        for sid in self.chat.active_streams:
            if sid.startswith(cid):
                await self.chat.cancel({"stream_id": sid})
        try:
            self.conversations.delete(cid)
        except NotFoundError as exc:
            raise p.RpcError(p.NOT_FOUND, "Conversa não encontrada") from exc
        self.bus.emit("conversation.deleted", {"id": cid})
        return {"ok": True}

    async def _conv_messages(self, params: dict) -> list:
        try:
            return self.conversations.messages(_require(params, "id"))
        except NotFoundError as exc:
            raise p.RpcError(p.NOT_FOUND, "Conversa não encontrada") from exc

    async def _conv_search(self, params: dict) -> list:
        return self.conversations.search(str(params.get("query", "")))

    async def _backup_create(self, _: dict) -> dict:
        try:
            info = create_backup(self.db, self.paths.backups, "manual")
        except BackupError as exc:
            raise p.RpcError(p.APP_ERROR, str(exc)) from exc
        self.bus.emit("backup.created", info.to_dict())
        return info.to_dict()

    async def _backup_list(self, _: dict) -> list:
        return [b.to_dict() for b in list_backups(self.paths.backups)]
