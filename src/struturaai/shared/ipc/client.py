"""Cliente JSON-RPC (usado pela interface e pelos testes).

Thread-safe. `call` bloqueia até a resposta; `call_async` chama um callback (na thread de
leitura — a interface reencaminha para a thread do Qt).
"""

from __future__ import annotations

import itertools
import logging
import threading
import time
from collections.abc import Callable
from typing import Any

from struturaai.shared.ipc import protocol as p
from struturaai.shared.ipc.transport import FramedConnection, connect

log = logging.getLogger(__name__)

ResultCallback = Callable[[Any, p.RpcError | None], None]
EventCallback = Callable[[int, str, dict[str, Any]], None]


class _Pending:
    __slots__ = ("callback", "done", "error", "value")

    def __init__(self, callback: ResultCallback | None) -> None:
        self.callback = callback
        self.done = threading.Event()
        self.value: Any = None
        self.error: p.RpcError | None = None


class RpcClient:
    def __init__(self, address: str, authkey: bytes, on_event: EventCallback | None = None,
                 on_disconnect: Callable[[], None] | None = None) -> None:
        self._address = address
        self._authkey = authkey
        self._on_event = on_event
        self._on_disconnect = on_disconnect
        self._conn: FramedConnection | None = None
        self._ids = itertools.count(1)
        self._pending: dict[str, _Pending] = {}
        self._lock = threading.Lock()
        self.last_seq = 0

    @property
    def connected(self) -> bool:
        return self._conn is not None and not self._conn.closed

    def connect(self, timeout: float = 20.0) -> None:
        deadline = time.monotonic() + timeout
        last_exc: Exception | None = None
        while time.monotonic() < deadline:
            try:
                raw = connect(self._address, self._authkey)
                break
            except (FileNotFoundError, OSError) as exc:  # pipe ainda não existe
                last_exc = exc
                time.sleep(0.1)
        else:
            raise ConnectionError(f"não foi possível conectar ao Core: {last_exc}")
        self._conn = FramedConnection(raw, self._on_message, self._closed, name="rpc-client")
        self._conn.start()

    def close(self) -> None:
        if self._conn:
            self._conn.close()

    def call_async(self, method: str, params: dict[str, Any] | None = None,
                   callback: ResultCallback | None = None) -> str:
        req_id = str(next(self._ids))
        pending = _Pending(callback)
        with self._lock:
            self._pending[req_id] = pending
        if not self.connected:
            self._finish(req_id, None, p.RpcError(p.APP_ERROR, "Sem conexão com o Core"))
            return req_id
        assert self._conn is not None
        self._conn.send(p.request(req_id, method, params))
        return req_id

    def call(self, method: str, params: dict[str, Any] | None = None, timeout: float = 30.0) -> Any:
        req_id = self.call_async(method, params)
        with self._lock:
            pending = self._pending.get(req_id)
        if pending is None:  # já finalizado (sem conexão)
            raise p.RpcError(p.APP_ERROR, "Sem conexão com o Core")
        if not pending.done.wait(timeout):
            with self._lock:
                self._pending.pop(req_id, None)
            raise TimeoutError(f"{method} não respondeu em {timeout}s")
        if pending.error:
            raise pending.error
        return pending.value

    # ------------------------------------------------------------------ internos
    def _finish(self, req_id: str, value: Any, error: p.RpcError | None) -> None:
        with self._lock:
            pending = self._pending.pop(req_id, None)
        if pending is None:
            return
        pending.value, pending.error = value, error
        pending.done.set()
        if pending.callback:
            try:
                pending.callback(value, error)
            except Exception:  # noqa: BLE001
                log.exception("erro no callback de resposta")

    def _on_message(self, data: bytes) -> None:
        msg = p.decode(data)
        if msg.get("method") == "event":
            ev = msg["params"]
            self.last_seq = max(self.last_seq, ev["seq"])
            if self._on_event:
                self._on_event(ev["seq"], ev["name"], ev["data"])
            return
        req_id = msg.get("id")
        if "error" in msg:
            e = msg["error"]
            self._finish(req_id, None, p.RpcError(e.get("code", p.APP_ERROR), e.get("message", ""), e.get("data")))
        else:
            self._finish(req_id, msg.get("result"), None)

    def _closed(self) -> None:
        with self._lock:
            ids = list(self._pending)
        for req_id in ids:
            self._finish(req_id, None, p.RpcError(p.APP_ERROR, "Conexão com o Core perdida"))
        if self._on_disconnect:
            self._on_disconnect()
