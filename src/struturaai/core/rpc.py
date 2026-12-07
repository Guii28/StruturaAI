"""Servidor JSON-RPC do Core sobre named pipe autenticado."""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Awaitable, Callable
from multiprocessing.connection import Listener
from typing import Any

from struturaai.core.events import EventBus
from struturaai.shared.ipc import protocol as p
from struturaai.shared.ipc.transport import FramedConnection, listen

log = logging.getLogger(__name__)

Handler = Callable[[dict[str, Any]], Awaitable[Any]]


class RpcServer:
    def __init__(self, address: str, authkey: bytes, loop: asyncio.AbstractEventLoop, bus: EventBus) -> None:
        self._address = address
        self._authkey = authkey
        self._loop = loop
        self._bus = bus
        self._handlers: dict[str, Handler] = {}
        self._connections: set[FramedConnection] = set()
        self._lock = threading.Lock()
        self._listener: Listener | None = None
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None
        bus.subscribe(self._broadcast)

    def register(self, method: str, handler: Handler) -> None:
        self._handlers[method] = handler

    def start(self) -> None:
        self._listener = listen(self._address, self._authkey)
        self._thread = threading.Thread(target=self._accept_loop, name="rpc-accept", daemon=True)
        self._thread.start()
        log.info("servidor RPC ouvindo")

    def stop(self) -> None:
        self._stopping.set()
        with self._lock:
            conns = list(self._connections)
        for c in conns:
            c.close()
        if self._listener is not None:
            try:
                self._listener.close()
            except OSError:
                pass

    @property
    def connection_count(self) -> int:
        with self._lock:
            return len(self._connections)

    def _accept_loop(self) -> None:
        assert self._listener is not None
        while not self._stopping.is_set():
            try:
                raw = self._listener.accept()
            except Exception as exc:  # noqa: BLE001 - autenticação falha, pipe fechado etc.
                if self._stopping.is_set():
                    return
                log.warning("conexão recusada: %s", type(exc).__name__)
                continue
            holder: dict[str, FramedConnection] = {}

            def on_message(data: bytes, h: dict[str, FramedConnection] = holder) -> None:
                self._loop.call_soon_threadsafe(self._spawn, h["conn"], data)

            def on_close(h: dict[str, FramedConnection] = holder) -> None:
                with self._lock:
                    self._connections.discard(h["conn"])
                log.info("cliente desconectado")

            conn = FramedConnection(raw, on_message, on_close, name="rpc-conn")
            holder["conn"] = conn
            with self._lock:
                self._connections.add(conn)
            conn.start()
            log.info("cliente conectado")

    def _spawn(self, conn: FramedConnection, data: bytes) -> None:
        self._loop.create_task(self._dispatch(conn, data))

    async def _dispatch(self, conn: FramedConnection, data: bytes) -> None:
        req_id = None
        try:
            msg = p.decode(data)
            req_id = msg.get("id")
            method = msg.get("method")
            handler = self._handlers.get(method or "")
            if handler is None:
                raise p.RpcError(p.METHOD_NOT_FOUND, f"Método desconhecido: {method}")
            params = msg.get("params") or {}
            if not isinstance(params, dict):
                raise p.RpcError(p.INVALID_PARAMS, "Parâmetros devem ser um objeto")
            value = await handler(params)
            conn.send(p.result(req_id, value))
        except p.RpcError as err:
            conn.send(p.error(req_id, err))
        except Exception as exc:  # noqa: BLE001
            log.exception("erro interno no método")
            conn.send(p.error(req_id, p.RpcError(p.INTERNAL_ERROR, f"Erro interno: {type(exc).__name__}")))

    def _broadcast(self, seq: int, name: str, data: dict[str, Any]) -> None:
        frame = p.event(seq, name, data)
        with self._lock:
            conns = list(self._connections)
        for c in conns:
            c.send(frame)
