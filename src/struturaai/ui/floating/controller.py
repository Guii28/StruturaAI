"""Controlador do assistente de desktop (exposto ao QML como `Assistant`).

Junta a janela flutuante, o atalho global, a bandeja e a inicialização com o Windows. A conversa
usa um ChatController próprio (mesma API do chat), para não trocar a conversa aberta no painel.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QEvent, QObject, QPoint, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtQuick import QQuickWindow

from struturaai.shared.hotkeys import DEFAULT_HOTKEY, Hotkey, key_name_from_vk, parse_hotkey
from struturaai.ui.floating import commands
from struturaai.ui.floating.hotkey import GlobalHotkey
from struturaai.ui.floating.tray import Tray, tray_state
from struturaai.ui.platform_win import StartupEntry, force_foreground

log = logging.getLogger(__name__)

DONE_FLASH_MS = 4000
SYNC_CHATS_MS = 150         # tempo para quem enviou receber a resposta do chat.send
SAVE_POSITION_MS = 600
TOP_MARGIN = 0.08           # distância do topo, em fração da altura da tela


class AssistantController(QObject):
    changed = Signal()               # atalho, inicialização, estado
    shown = Signal()                 # a janela flutuante apareceu (o QML foca o campo)
    notice = Signal(str)             # aviso mostrado dentro da janela flutuante

    def __init__(self, link, app_ctrl, chat, ollama, actions, memory, hotkey: GlobalHotkey,
                 startup: StartupEntry, icons_dir: Path, tray_visible: bool,
                 quit_app: Callable[[], None], main_chat=None) -> None:
        super().__init__()
        self._link = link
        self._app = app_ctrl
        self._chat = chat
        self._main_chat = main_chat
        self._quitting = False
        self._ollama = ollama
        self._actions = actions
        self._memory = memory
        self._hotkey = hotkey
        self._startup = startup
        self._quit = quit_app
        self._window: QQuickWindow | None = None
        self._main: QQuickWindow | None = None
        self._streams: set[str] = set()
        self._error = False
        self._done = False
        self._listening = False
        self._capturing = False
        self._applied: tuple[str, bool] | None = None
        self._placed = QPoint()
        self._tray_hint_shown = False
        self._closed = False

        self.tray = Tray(icons_dir, {
            "main": self.openMain, "assistant": self.show, "new": self.openNewConversation,
            "settings": self.openSettings, "startup": self.setStartup, "quit": self.quit,
        }, tray_visible, self)

        self._done_timer = QTimer(self, singleShot=True, interval=DONE_FLASH_MS)
        self._done_timer.timeout.connect(self._clear_done)
        self._save_timer = QTimer(self, singleShot=True, interval=SAVE_POSITION_MS)
        self._save_timer.timeout.connect(self.savePosition)

        hotkey.activated.connect(self.toggle)
        app_ctrl.settingsChanged.connect(self._apply_settings)
        link.event.connect(self._on_event)
        link.stateChanged.connect(self._refresh_state)
        ollama.changed.connect(self._refresh_state)
        actions.pendingChanged.connect(self._refresh_state)
        memory.openRequested.connect(self.openMain)
        self._sync_startup()
        self._refresh_state()

    # ------------------------------------------------------------------ janelas
    def attach(self, main: QQuickWindow, floating: QQuickWindow) -> None:
        self._main, self._window = main, floating
        main.installEventFilter(self)
        floating.xChanged.connect(self._moved)
        floating.yChanged.connect(self._moved)
        floating.heightChanged.connect(self._keep_on_screen)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802
        """Fechar o painel mantém o assistente na bandeja (se o usuário quiser); senão, encerra."""
        if obj is self._main and event.type() == QEvent.Type.Close and not (self._closed or self._quitting):
            if self.keepInTray:
                if not self._tray_hint_shown:
                    self._tray_hint_shown = True
                    self.tray.notify("Continuo na bandeja. Use o atalho ou o ícone para me chamar.")
            else:
                QTimer.singleShot(0, self._quit)
        return False

    def _get_keep_in_tray(self) -> bool:
        return self.tray.available and self._app.settings.get("assistant.close_to_tray", True)

    keepInTray = Property(bool, _get_keep_in_tray, notify=changed)

    def _get_visible(self) -> bool:
        return self._window is not None and self._window.isVisible()

    visible = Property(bool, _get_visible, notify=changed)

    @Slot()
    def show(self) -> None:
        win = self._window
        if win is None:
            return
        if not win.isVisible():
            self._place()
            win.show()
        win.raise_()
        win.requestActivate()
        force_foreground(int(win.winId()))
        self._error = self._done = False
        self._refresh_state()
        self.shown.emit()
        self.changed.emit()

    @Slot()
    def hide(self) -> None:
        if self._window is not None and self._window.isVisible():
            if self._save_timer.isActive():
                self._save_timer.stop()
                self.savePosition()
            self._window.hide()
            self.changed.emit()

    @Slot()
    def toggle(self) -> None:
        """Atalho global: abre, traz à frente se estiver atrás de outra janela, ou esconde."""
        if self._capturing:
            return
        if self._window is not None and self._window.isVisible() and self._window.isActive():
            self.hide()
        else:
            self.show()

    def _raise_main(self) -> None:
        if self._main is None:
            return
        # tira só o "minimizado": show()/showNormal() desfariam a janela maximizada
        self._main.setWindowStates(self._main.windowStates() & ~Qt.WindowState.WindowMinimized)
        self._main.setVisible(True)
        self._main.raise_()
        self._main.requestActivate()
        force_foreground(int(self._main.winId()))

    @Slot()
    @Slot(int)
    def openMain(self, section: int = -1) -> None:
        self.hide()
        if self._main is not None and section >= 0:
            self._main.setProperty("section", section)
        self._raise_main()

    @Slot()
    def openConversationInMain(self) -> None:
        cid = self._chat.currentId
        if cid:
            self._memory.openConversationRequested.emit(cid)   # o painel já abre conversas por este sinal
        self.openMain(1)

    @Slot()
    def openSettings(self) -> None:
        self.openMain(commands.SETTINGS_SECTION)

    @Slot()
    def openNewConversation(self) -> None:
        self._chat.newConversation()
        self.show()

    @Slot()
    def quit(self) -> None:
        self._quitting = True        # o encerramento fecha as janelas: não é "ir para a bandeja"
        self._quit()

    # ------------------------------------------------------------------ posição
    def _saved_position(self) -> QPoint | None:
        if not self._app.settings.get("assistant.remember_position", True):
            return None
        try:
            x, y = (int(v) for v in self._app.settings.get("assistant.window_position", "").split(","))
        except ValueError:
            return None
        # um monitor pode ter sido desconectado: só vale se o topo da janela ainda aparecer
        probe = QPoint(x + 40, y + 20)
        return QPoint(x, y) if any(s.availableGeometry().contains(probe) for s in QGuiApplication.screens()) \
            else None

    def default_position(self) -> QPoint:
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        return QPoint(area.x() + (area.width() - self._window.width()) // 2,
                      area.y() + int(area.height() * TOP_MARGIN))

    def _place(self) -> None:
        self._placed = self._saved_position() or self.default_position()
        self._window.setPosition(self._placed)
        self._keep_on_screen()

    def _keep_on_screen(self, *_: Any) -> None:
        """A janela cresce para baixo com a resposta; sobe o necessário para continuar visível."""
        win = self._window
        if win is None or win.screen() is None:
            return
        area = win.screen().availableGeometry()
        x = max(area.x(), min(win.x(), area.x() + area.width() - win.width()))
        y = max(area.y(), min(win.y(), area.y() + area.height() - win.height()))
        if (x, y) != (win.x(), win.y()):
            self._placed = QPoint(x, y)       # ajuste automático não vira posição escolhida
            win.setPosition(self._placed)

    def _moved(self, *_: Any) -> None:
        if self._window is not None and self._window.isVisible() and self._window.position() != self._placed:
            self._save_timer.start()

    @Slot()
    def savePosition(self) -> None:
        if self._window is None or not self._app.settings.get("assistant.remember_position", True):
            return
        pos = self._window.position()
        self._placed = pos
        value = f"{pos.x()},{pos.y()}"
        if value != self._app.settings.get("assistant.window_position", ""):
            self._app.setSetting("assistant.window_position", value)

    @Slot()
    def resetPosition(self) -> None:
        self._save_timer.stop()
        self._app.setSetting("assistant.window_position", "")
        if self._window is not None:
            self._placed = self.default_position()
            self._window.setPosition(self._placed)

    # ------------------------------------------------------------------ mensagens e comandos
    @Slot(str, result="QVariantList")
    def suggestions(self, text: str) -> list:
        return commands.suggestions(text)

    @Slot(str, result=bool)
    def submit(self, text: str) -> bool:
        """Executa o texto digitado. True quando o campo pode ser limpo."""
        action = commands.resolve(text)
        if action.kind == "error":
            self.notice.emit(action.value)
            return False
        if action.kind == "new":
            self._chat.newConversation()
        elif action.kind == "open":
            self.openMain(action.section)
        elif action.kind == "search":
            self._memory.search(action.value)
            self.openMain(action.section)
        else:
            # recusar aqui mantém o texto no campo em vez de perdê-lo num envio que falharia
            problem = ""
            if self._link.state != "ready":
                problem = "O StruturaAI ainda está iniciando. Tente de novo em instantes."
            elif self._ollama.state != "connected":
                problem = "O Ollama não está conectado. Abra o Ollama e tente de novo."
            elif not self._chat.modelAvailable:
                problem = "Nenhum modelo disponível no Ollama."
            elif self._chat.streaming:
                problem = "Aguarde a resposta atual ou interrompa-a."
            if problem:
                self.notice.emit(problem)
                return False
            return self._chat.send(action.value)
        return True

    # ------------------------------------------------------------------ atalho global
    def _apply_settings(self) -> None:
        cfg = self._app.settings
        if not cfg:
            return
        wanted = (cfg.get("assistant.hotkey", DEFAULT_HOTKEY), cfg.get("assistant.hotkey_enabled", True))
        if wanted != self._applied and not self._capturing:
            self._register(*wanted)
        self.changed.emit()

    def _register(self, text: str, enabled: bool) -> None:
        self._applied = (text, enabled)
        if not self._hotkey.set(text, enabled) and enabled:
            self._app.toast.emit("error", self._hotkey.error)
            self.tray.notify(self._hotkey.error)
        self.changed.emit()

    def _get_hotkey_label(self) -> str:
        current: Hotkey | None = self._hotkey.current
        if current is None:
            current = parse_hotkey(DEFAULT_HOTKEY)
        return current.label

    hotkeyLabel = Property(str, _get_hotkey_label, notify=changed)

    def _get_hotkey_error(self) -> str:
        return self._hotkey.error

    hotkeyError = Property(str, _get_hotkey_error, notify=changed)

    def _get_hotkey_active(self) -> bool:
        return self._hotkey.registered

    hotkeyActive = Property(bool, _get_hotkey_active, notify=changed)

    def _get_capturing(self) -> bool:
        return self._capturing

    capturing = Property(bool, _get_capturing, notify=changed)

    @Slot()
    def beginCapture(self) -> None:
        """Libera o atalho atual enquanto o usuário aperta a nova combinação."""
        self._capturing = True
        self._hotkey.release()
        self.changed.emit()

    @Slot()
    def endCapture(self) -> None:
        if not self._capturing:
            return
        self._capturing = False
        self._applied = None
        self._apply_settings()

    @Slot(int, int, int, result=bool)
    def captureKey(self, key: int, modifiers: int, native_vk: int) -> bool:
        """Recebe a tecla apertada na tela de configurações. True quando o atalho foi aceito."""
        name = "Space" if key == Qt.Key.Key_Space else key_name_from_vk(native_vk)
        if not name:
            return False             # ainda só Ctrl/Alt/Shift, ou tecla não aceita
        flags = (("Ctrl", Qt.KeyboardModifier.ControlModifier), ("Alt", Qt.KeyboardModifier.AltModifier),
                 ("Shift", Qt.KeyboardModifier.ShiftModifier), ("Win", Qt.KeyboardModifier.MetaModifier))
        text = "+".join([label for label, flag in flags if modifiers & flag.value] + [name])
        try:
            hotkey = parse_hotkey(text)
        except ValueError as exc:
            self._app.toast.emit("error", str(exc))
            return False
        self._capturing = False
        enabled = self._app.settings.get("assistant.hotkey_enabled", True)
        if not self._hotkey.set(hotkey.text, enabled) and enabled:
            # combinação ocupada: avisa e volta para a anterior, sem gravar
            self._app.toast.emit("error", self._hotkey.error)
            self._register(self._app.settings.get("assistant.hotkey", DEFAULT_HOTKEY), enabled)
            return False
        self._applied = (hotkey.text, enabled)
        self.changed.emit()
        self._app.setSetting("assistant.hotkey", hotkey.text)
        return True

    # ------------------------------------------------------------------ iniciar com o Windows
    def _get_startup(self) -> bool:
        return self._startup.enabled()

    startupEnabled = Property(bool, _get_startup, notify=changed)

    @Slot(bool)
    def setStartup(self, enabled: bool) -> None:
        try:
            self._startup.set_enabled(enabled)
        except OSError as exc:
            log.warning("inicialização com o Windows não alterada: %s", type(exc).__name__)
            self._app.toast.emit("error", "Não foi possível alterar a inicialização com o Windows.")
        self._sync_startup()
        self.changed.emit()

    def _sync_startup(self) -> None:
        self.tray.menu_actions["startup"].setChecked(self._startup.enabled())

    # ------------------------------------------------------------------ estado (bandeja e avatar)
    def _on_event(self, name: str, data: dict) -> None:
        if name == "chat.started":
            self._streams.add(data["stream_id"])
            self._error = self._done = False
            sid, cid = data["stream_id"], data.get("conversation_id")
            QTimer.singleShot(SYNC_CHATS_MS, self, lambda: self._sync_chats(cid, sid))
        elif name == "chat.done":
            self._streams.discard(data["stream_id"])
            status = data["message"].get("status")
            self._error = status == "error"
            self._done = status == "complete" and not self._streams
            if self._done:
                self._done_timer.start()
        else:
            return
        self._refresh_state()

    def _sync_chats(self, cid: str, stream_id: str) -> None:
        """A mesma conversa aberta no painel e no assistente: quem não enviou recarrega."""
        for chat in (self._chat, self._main_chat):
            if chat is not None and chat.currentId == cid and chat._stream_id != stream_id:
                chat.open(cid)

    def _clear_done(self) -> None:
        self._done = False
        self._refresh_state()

    def _refresh_state(self) -> None:
        if self._link.state != "ready":
            self._streams.clear()
        state = tray_state(core=self._link.state, ollama=self._ollama.state, listening=self._listening,
                           streaming=bool(self._streams), pending=bool(self._actions.pending),
                           error=self._error, done=self._done)
        if state != self.tray.state:
            self.tray.set_state(state)
            self.changed.emit()

    def _get_state(self) -> str:
        return self.tray.state

    state = Property(str, _get_state, notify=changed)

    @Slot(bool)
    def setListening(self, listening: bool) -> None:
        """Usado pelo botão de voz (frente de voz) para mostrar o estado "ouvindo"."""
        self._listening = listening
        self._refresh_state()

    # ------------------------------------------------------------------ encerramento
    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._done_timer.stop()
        self._save_timer.stop()
        self._hotkey.close()
        self.tray.close()
        if self._window is not None:
            self._window.hide()
