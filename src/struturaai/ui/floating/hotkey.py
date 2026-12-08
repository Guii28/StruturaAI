"""Atalho global do Windows (RegisterHotKey), recebido pelo laço de eventos do Qt."""

from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes
from typing import Protocol

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Signal

from struturaai.shared.hotkeys import Hotkey, parse_hotkey

log = logging.getLogger(__name__)

WM_HOTKEY = 0x0312
MOD_NOREPEAT = 0x4000
ERROR_HOTKEY_ALREADY_REGISTERED = 1409
HOTKEY_ID = 0x5A01


class HotkeyApi(Protocol):
    def register(self, hotkey_id: int, modifiers: int, vk: int) -> int:
        """Retorna 0 em caso de sucesso ou o código de erro do Windows."""

    def unregister(self, hotkey_id: int) -> None: ...


class WindowsHotkeyApi:
    def __init__(self) -> None:
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        self._user32.RegisterHotKey.restype = wintypes.BOOL
        self._user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        self._user32.UnregisterHotKey.restype = wintypes.BOOL

    def register(self, hotkey_id: int, modifiers: int, vk: int) -> int:
        # hWnd nulo: o WM_HOTKEY chega na fila desta thread, mesmo com todas as janelas fechadas.
        if self._user32.RegisterHotKey(None, hotkey_id, modifiers, vk):
            return 0
        return ctypes.get_last_error() or -1

    def unregister(self, hotkey_id: int) -> None:
        self._user32.UnregisterHotKey(None, hotkey_id)


class NullHotkeyApi:
    """Sem efeito no sistema (testes com tela virtual e sistemas que não são Windows)."""

    def register(self, hotkey_id: int, modifiers: int, vk: int) -> int:
        return 0

    def unregister(self, hotkey_id: int) -> None:
        pass


def default_api(offscreen: bool) -> HotkeyApi:
    return WindowsHotkeyApi() if sys.platform == "win32" and not offscreen else NullHotkeyApi()


class _Filter(QAbstractNativeEventFilter):
    def __init__(self, owner: GlobalHotkey) -> None:
        super().__init__()
        self._owner = owner

    def nativeEventFilter(self, event_type, message):  # noqa: N802
        if bytes(event_type) in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                self._owner.activated.emit()
                return True, 0
        return False, 0


class GlobalHotkey(QObject):
    activated = Signal()
    changed = Signal()

    def __init__(self, api: HotkeyApi, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._api = api
        self._current: Hotkey | None = None
        self._registered = False
        self.error = ""
        self._filter = _Filter(self)
        app = QCoreApplication.instance()
        if app is not None:
            app.installNativeEventFilter(self._filter)

    @property
    def registered(self) -> bool:
        return self._registered

    @property
    def current(self) -> Hotkey | None:
        return self._current

    def set(self, text: str, enabled: bool = True) -> bool:
        """Registra o atalho. Em caso de conflito, `error` explica e nada fica registrado."""
        self.release()
        self.error = ""
        try:
            self._current = parse_hotkey(text)
        except ValueError as exc:
            self._current, self.error = None, str(exc)
        if self._current is not None and enabled:
            code = self._api.register(HOTKEY_ID, self._current.modifiers | MOD_NOREPEAT, self._current.vk)
            if code == 0:
                self._registered = True
            elif code == ERROR_HOTKEY_ALREADY_REGISTERED:
                self.error = (f"O atalho {self._current.label} já está em uso por outro programa. "
                              "Escolha outro em Configurações > Assistente de desktop.")
            else:
                self.error = f"O Windows não aceitou o atalho {self._current.label} (erro {code})."
            if self.error:
                log.warning("atalho global não registrado (erro %s)", code)
        self.changed.emit()
        return not self.error

    def release(self) -> None:
        if self._registered:
            self._api.unregister(HOTKEY_ID)
            self._registered = False

    def close(self) -> None:
        self.release()
        app = QCoreApplication.instance()
        if app is not None:
            app.removeNativeEventFilter(self._filter)
