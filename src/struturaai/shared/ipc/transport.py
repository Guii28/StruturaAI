"""Transporte local por named pipe do Windows, com autenticação HMAC.

Usa multiprocessing.connection (biblioteca padrão, família AF_PIPE). Apenas bytes são
trafegados (send_bytes/recv_bytes): pickle nunca é usado.
"""

from __future__ import annotations

import logging
import os
import queue
import secrets
import threading
from collections.abc import Callable
from multiprocessing.connection import Client, Connection, Listener

log = logging.getLogger(__name__)

ENV_PIPE = "STRUTURAAI_PIPE"
ENV_AUTHKEY = "STRUTURAAI_AUTHKEY"


def new_pipe_name() -> str:
    prefix = "\\" * 2 + ".\\pipe\\"
    return f"{prefix}struturaai-core-{os.getpid()}-{secrets.token_hex(6)}"


def new_authkey() -> bytes:
    return secrets.token_bytes(32)


class FramedConnection:
    """Conexão com leitura em thread própria e escrita por fila (nunca bloqueia quem envia)."""

    def __init__(self, conn: Connection, on_message: Callable[[bytes], None],
                 on_close: Callable[[], None], name: str) -> None:
        self._conn = conn
        self._on_message = on_message
        self._on_close = on_close
        self._out: queue.Queue[bytes | None] = queue.Queue()
        self._closed = threading.Event()
        self._reader = threading.Thread(target=self._read_loop, name=f"{name}-reader", daemon=True)
        self._writer = threading.Thread(target=self._write_loop, name=f"{name}-writer", daemon=True)

    def start(self) -> None:
        self._reader.start()
        self._writer.start()

    @property
    def closed(self) -> bool:
        return self._closed.is_set()

    def send(self, data: bytes) -> None:
        if not self._closed.is_set():
            self._out.put(data)

    def close(self) -> None:
        if self._closed.is_set():
            return
        self._closed.set()
        self._out.put(None)
        try:
            self._conn.close()
        except OSError:
            pass
        try:
            self._on_close()
        except Exception:  # noqa: BLE001
            log.exception("erro no callback de fechamento")

    def _read_loop(self) -> None:
        try:
            while not self._closed.is_set():
                data = self._conn.recv_bytes()
                try:
                    self._on_message(data)
                except Exception:  # noqa: BLE001
                    log.exception("erro ao processar mensagem recebida")
        except (EOFError, OSError):
            pass
        finally:
            self.close()

    def _write_loop(self) -> None:
        while True:
            item = self._out.get()
            if item is None or self._closed.is_set():
                return
            try:
                self._conn.send_bytes(item)
            except (EOFError, OSError):
                self.close()
                return


def listen(address: str, authkey: bytes) -> Listener:
    return Listener(address=address, family="AF_PIPE", authkey=authkey)


def connect(address: str, authkey: bytes) -> Connection:
    return Client(address=address, family="AF_PIPE", authkey=authkey)
