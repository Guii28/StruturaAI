"""Integração com o Windows 11 usada pela interface."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

DWMWA_USE_IMMERSIVE_DARK_MODE = 20


def set_dark_title_bar(win_id: int, dark: bool) -> None:
    """Barra de título escura/clara seguindo o tema escolhido no app (não só o do sistema)."""
    if sys.platform != "win32" or not win_id:
        return
    value = ctypes.c_int(1 if dark else 0)
    try:
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(win_id), DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(value), ctypes.sizeof(value))
    except OSError:
        pass


def set_app_user_model_id(app_id: str) -> None:
    """Faz a barra de tarefas agrupar e exibir o ícone do StruturaAI (e não o do Python)."""
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(app_id))
        except OSError:
            pass


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "StruturaAI"


def force_foreground(win_id: int) -> None:
    """Dá o foco do teclado à janela chamada pelo atalho, mesmo estando em outro programa."""
    if sys.platform != "win32" or not win_id:
        return
    try:
        ctypes.windll.user32.SetForegroundWindow(ctypes.c_void_p(win_id))
    except OSError:
        pass


def startup_command() -> str:
    """Linha gravada no registro: abre o StruturaAI já na bandeja, sem janela de console."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --minimized'
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    exe = pythonw if pythonw.exists() else Path(sys.executable)
    return f'"{exe}" -m struturaai.entrypoints.ui_main --minimized'


class RunRegistry:
    """Chave Run do usuário atual (não exige administrador)."""

    def read(self) -> str | None:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                return str(winreg.QueryValueEx(key, RUN_VALUE)[0])
        except OSError:
            return None

    def write(self, command: str) -> None:
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, command)

    def delete(self) -> None:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, RUN_VALUE)
        except FileNotFoundError:
            pass


class MemoryRegistry:
    """Substituto em memória (testes e sistemas que não são Windows)."""

    def __init__(self) -> None:
        self.value: str | None = None

    def read(self) -> str | None:
        return self.value

    def write(self, command: str) -> None:
        self.value = command

    def delete(self) -> None:
        self.value = None


class StartupEntry:
    """Iniciar com o Windows. O registro é a fonte da verdade (o instalador também o usa)."""

    def __init__(self, registry: RunRegistry | MemoryRegistry) -> None:
        self._registry = registry

    def enabled(self) -> bool:
        return self._registry.read() is not None

    def set_enabled(self, enabled: bool) -> None:
        if enabled:
            self._registry.write(startup_command())
        else:
            self._registry.delete()


def default_startup_entry(offscreen: bool) -> StartupEntry:
    return StartupEntry(RunRegistry() if sys.platform == "win32" and not offscreen else MemoryRegistry())
