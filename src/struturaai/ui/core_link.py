"""Ligação da interface com o Core: inicia, supervisiona, reconecta e reinicia o processo Core.

Respostas e eventos chegam em threads de leitura e são reencaminhados para a thread do Qt
por sinais (conexão enfileirada), então os controladores só tocam o QML na thread certa.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from struturaai.shared.core_launcher import CoreProcess, launch_core
from struturaai.shared.ipc.client import RpcClient
from struturaai.shared.ipc.protocol import RpcError
from struturaai.shared.winproc import KillOnCloseJob

log = logging.getLogger(__name__)

MAX_RESTARTS_PER_MINUTE = 5


class CoreLink(QObject):
    stateChanged = Signal()
    event = Signal(str, "QVariantMap")
    ready = Signal()
    _deliver = Signal(object, object, object)       # callback, valor, erro
    _deliver_event = Signal(str, object)
    _connected = Signal(object, object)              # processo, cliente
    _lost = Signal(int)                              # geração

    def __init__(self, data_dir: Path | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._data_dir = data_dir
        self._state = "starting"
        self._error = ""
        self._proc: CoreProcess | None = None
        self._client: RpcClient | None = None
        self._generation = 0
        self._restarts: list[float] = []
        self._shutting_down = False
        self._job = KillOnCloseJob()
        self._deliver.connect(self._on_deliver)
        self._deliver_event.connect(self._on_deliver_event)
        self._connected.connect(self._on_connected)
        self._lost.connect(self._on_lost)

    # ------------------------------------------------------------------ propriedades
    def _get_state(self) -> str:
        return self._state

    def _get_error(self) -> str:
        return self._error

    state = Property(str, _get_state, notify=stateChanged)
    error = Property(str, _get_error, notify=stateChanged)

    def _set_state(self, state: str, error: str = "") -> None:
        if (state, error) != (self._state, self._error):
            self._state, self._error = state, error
            log.info("estado do Core: %s", state)
            self.stateChanged.emit()

    # ------------------------------------------------------------------ ciclo de vida
    def start(self) -> None:
        self._generation += 1
        gen = self._generation
        self._set_state("starting" if gen == 1 else "restarting")
        try:
            proc = launch_core(self._data_dir)
        except OSError as exc:
            self._set_state("failed", f"Não foi possível iniciar o Core: {exc}")
            return
        self._job.add(proc.pid)

        def boot() -> None:
            client = RpcClient(proc.pipe, proc.authkey,
                               on_event=lambda s, n, d: self._deliver_event.emit(n, d),
                               on_disconnect=lambda: self._lost.emit(gen))
            try:
                client.connect(timeout=30)
            except ConnectionError:
                self._lost.emit(gen)
                return
            self._connected.emit(proc, client)

        threading.Thread(target=boot, name="core-boot", daemon=True).start()

    def shutdown(self) -> None:
        self._shutting_down = True
        if self._client and self._client.connected:
            try:
                self._client.call("system.shutdown", timeout=3)
            except Exception:  # noqa: BLE001
                pass
            self._client.close()
        if self._proc:
            try:
                self._proc.process.wait(8)
            except Exception:  # noqa: BLE001
                self._proc.process.kill()

    @Slot(object, object)
    def _on_connected(self, proc: CoreProcess, client: RpcClient) -> None:
        self._proc, self._client = proc, client
        self._set_state("ready")
        self.ready.emit()

    @Slot(int)
    def _on_lost(self, gen: int) -> None:
        if self._shutting_down or gen != self._generation:
            return
        if self._proc and self._proc.alive():
            self._proc.process.kill()
        now = time.monotonic()
        self._restarts = [t for t in self._restarts if now - t < 60]
        if len(self._restarts) >= MAX_RESTARTS_PER_MINUTE:
            self._set_state("failed", "O Core parou várias vezes seguidas. Veja os logs em Configurações > Geral.")
            return
        self._restarts.append(now)
        delay = 2 ** (len(self._restarts) - 1)
        log.warning("Core desconectado; reiniciando em %ss", delay)
        self._set_state("restarting")
        QTimer.singleShot(int(delay * 1000), self.start)

    @Slot()
    def retry(self) -> None:
        self._restarts.clear()
        self.start()

    # ------------------------------------------------------------------ chamadas
    def call(self, method: str, params: dict[str, Any] | None = None,
             callback: Callable[[Any, RpcError | None], None] | None = None) -> None:
        if not self._client or not self._client.connected:
            if callback:
                callback(None, RpcError(-32000, "O Core ainda não está pronto"))
            return
        self._client.call_async(method, params,
                                lambda v, e: self._deliver.emit(callback, v, e) if callback else None)

    @Slot(object, object, object)
    def _on_deliver(self, callback, value, error) -> None:
        if callback:
            callback(value, error)

    @Slot(str, object)
    def _on_deliver_event(self, name: str, data: object) -> None:
        self.event.emit(name, data)
