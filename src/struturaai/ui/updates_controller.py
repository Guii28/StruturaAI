"""Atualizações na interface: verificar, baixar e instalar uma nova versão.

O trabalho pesado é do Core. Aqui só se acompanha o estado e, quando o instalador é iniciado,
o aplicativo se encerra para que o instalador possa trocar os arquivos (os dados do usuário não são tocados).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QCoreApplication, QObject, QUrl, Signal, Slot

from struturaai.ui.controllers import AppController, _err_text
from struturaai.ui.core_link import CoreLink

log = logging.getLogger(__name__)


def _local_path(value: str) -> str:
    """Aceita caminho do Windows ou a URL file:// devolvida pelo FileDialog."""
    if value.startswith("file:"):
        return QUrl(value).toLocalFile()
    return str(Path(value))


class UpdatesController(QObject):
    changed = Signal()
    progressChanged = Signal()

    def __init__(self, link: CoreLink, app: AppController, quit_fn=None) -> None:
        super().__init__()
        self._link = link
        self._app = app
        self._quit = quit_fn or QCoreApplication.quit
        self._state = "idle"
        self._version = ""
        self._notes = ""
        self._size = 0
        self._current = ""
        self._message = ""
        self._error = ""
        self._progress = 0.0
        self._startup_checked = False
        link.ready.connect(self._on_ready)
        link.event.connect(self._on_event)

    # ------------------------------------------------------------------ propriedades
    @Property(str, notify=changed)
    def state(self) -> str:
        return self._state

    @Property(str, notify=changed)
    def version(self) -> str:
        return self._version

    @Property(str, notify=changed)
    def notes(self) -> str:
        return self._notes

    @Property(int, notify=changed)
    def size(self) -> int:
        return self._size

    @Property(str, notify=changed)
    def currentVersion(self) -> str:
        return self._current

    @Property(str, notify=changed)
    def message(self) -> str:
        return self._message

    @Property(str, notify=changed)
    def error(self) -> str:
        return self._error

    @Property(float, notify=progressChanged)
    def progress(self) -> float:
        return self._progress

    # ------------------------------------------------------------------ eventos
    def _on_ready(self) -> None:
        self.refresh(check_if_enabled=not self._startup_checked)

    def _on_event(self, name: str, data: dict) -> None:
        if name == "update.progress":
            total = data.get("total") or 0
            self._progress = min(1.0, data.get("done", 0) / total) if total else 0.0
            self.progressChanged.emit()
        elif name == "update.installing":
            self._state = "installing"
            self.changed.emit()
            self._quit()   # o instalador também fecha o app (/CLOSEAPPLICATIONS), mas sair antes é mais limpo
        elif name == "settings.changed":
            self.refresh()

    def _set(self, state: str, error: str = "", message: str | None = None) -> None:
        self._state, self._error = state, error
        if message is not None:
            self._message = message
        self.changed.emit()

    # ------------------------------------------------------------------ ações
    @Slot()
    def refresh(self, check_if_enabled: bool = False) -> None:
        def done(v: dict[str, Any], err) -> None:
            if err:
                return
            self._current = v.get("current_version", "")
            self._version, self._notes, self._size = v.get("version", ""), v.get("notes", ""), v.get("size", 0)
            busy = self._state in ("checking", "downloading", "installing")
            if not busy:
                self._state = v["state"] if v["state"] != "checking" else "idle"
                self._message = v.get("message", "") if v["state"] == "disabled" else self._message
                self._error = "" if v["state"] != "error" else v.get("message", "")
            self.changed.emit()
            if check_if_enabled and not self._startup_checked and v["state"] == "idle" and v.get("check_on_start"):
                self._startup_checked = True
                self._check(silent=True)

        self._link.call("update.status", None, done)

    @Slot()
    def check(self) -> None:
        self._check(silent=False)

    def _check(self, silent: bool) -> None:
        if self._state in ("checking", "downloading", "installing"):
            return
        self._set("checking", message="Verificando…")

        def done(v, err) -> None:
            if err:
                if silent:   # na verificação automática, uma falha de rede não incomoda
                    log.info("verificação automática de atualização falhou")
                    self._set("idle", message="")
                else:
                    self._set("error", _err_text(err))
                return
            self._version, self._notes, self._size = v["version"], v["notes"], v["size"]
            if v["available"]:
                self._progress = 0.0
                self.progressChanged.emit()
                self._set("available", message=f"Versão {v['version']} disponível.")
            else:
                self._set("idle", message="Você já está na versão mais recente.")

        self._link.call("update.check", None, done)

    @Slot()
    def download(self) -> None:
        if self._state not in ("available", "error") or not self._version:
            return
        self._progress = 0.0
        self.progressChanged.emit()
        self._set("downloading", message="Baixando a atualização…")

        def done(_, err) -> None:
            if err:
                self._set("error", _err_text(err))
            else:
                self._set("ready", message="Atualização baixada e verificada.")

        self._link.call("update.download", None, done)

    @Slot()
    def install(self) -> None:
        if self._state not in ("ready", "error"):
            return
        self._set("installing", message="Fazendo backup e iniciando a instalação…")

        def done(_, err) -> None:
            if err:
                self._set("ready", _err_text(err))   # a atualização continua pronta para nova tentativa

        self._link.call("update.install", None, done)

    @Slot(str, str)
    def installFromFile(self, exe: str, manifest: str) -> None:
        if self._state in ("checking", "downloading", "installing"):
            return
        self._set("installing", message="Verificando o instalador e fazendo backup…")

        def done(_, err) -> None:
            if err:
                self._set("error", _err_text(err))

        self._link.call("update.install_file", {"installer": _local_path(exe), "manifest": _local_path(manifest)}, done)
