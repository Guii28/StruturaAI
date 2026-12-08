"""Ícone na bandeja do Windows. O desenho do capacete (oficial) indica o estado do assistente."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

# estado -> (arquivo gerado a partir do capacete oficial, texto)
STATES = {
    "ready": ("tray-repouso.ico", "pronto"),
    "listening": ("tray-trabalhando.ico", "ouvindo"),
    "thinking": ("tray-trabalhando.ico", "pensando"),
    "waiting": ("tray-esperando.ico", "aguardando você"),
    "done": ("tray-concluido.ico", "resposta pronta"),
    "error": ("tray-bloqueado.ico", "erro"),
}


def tray_state(*, core: str, ollama: str, listening: bool = False, streaming: bool = False,
               pending: bool = False, error: bool = False, done: bool = False) -> str:
    """Um único estado a partir de tudo o que está acontecendo (o mais urgente vence)."""
    if core == "failed" or error:
        return "error"
    if pending:
        return "waiting"
    if listening:
        return "listening"
    if streaming:
        return "thinking"
    if core != "ready" or ollama == "disconnected":
        return "waiting"
    return "done" if done else "ready"


def tray_supported(offscreen: bool) -> bool:
    return (not offscreen and isinstance(QApplication.instance(), QApplication)
            and QSystemTrayIcon.isSystemTrayAvailable())


class Tray(QObject):
    """Ícone e menu. `actions` traz as funções chamadas por cada item do menu."""

    def __init__(self, icons_dir: Path, actions: dict[str, Callable], visible: bool,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._icons = {name: QIcon(str(icons_dir / file)) for name, (file, _) in STATES.items()}
        self.state = ""
        self.available = visible
        self.menu = QMenu()
        self.menu_actions: dict[str, QAction] = {}
        for key, label in (("main", "Abrir StruturaAI"), ("assistant", "Abrir assistente"),
                           ("new", "Nova conversa"), (None, ""), ("settings", "Configurações"),
                           ("startup", "Iniciar com o Windows"), (None, ""), ("quit", "Encerrar")):
            if key is None:
                self.menu.addSeparator()
                continue
            action = QAction(label, self.menu)
            if key == "startup":
                action.setCheckable(True)
                action.triggered.connect(lambda checked, f=actions[key]: f(checked))
            else:
                action.triggered.connect(lambda _checked=False, f=actions[key]: f())
            self.menu.addAction(action)
            self.menu_actions[key] = action
        self.icon = QSystemTrayIcon(self)
        self.icon.setContextMenu(self.menu)
        clicks = (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick)
        self.icon.activated.connect(lambda reason: actions["main"]() if reason in clicks else None)
        self.icon.messageClicked.connect(actions["main"])
        self.set_state("waiting")
        if visible:
            self.icon.show()

    def set_state(self, state: str) -> None:
        if state == self.state:
            return
        self.state = state
        self.icon.setIcon(self._icons[state])
        self.icon.setToolTip(f"StruturaAI · {STATES[state][1]}")

    def notify(self, text: str) -> None:
        if self.available:
            self.icon.showMessage("StruturaAI", text, self._icons[self.state], 6000)

    def close(self) -> None:
        self.icon.hide()
        self.menu.deleteLater()
