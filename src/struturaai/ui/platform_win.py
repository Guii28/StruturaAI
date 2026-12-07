"""Integração com o Windows 11 usada pela interface."""

from __future__ import annotations

import ctypes
import sys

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
