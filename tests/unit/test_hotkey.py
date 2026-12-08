"""Atalho global (com a API do Windows simulada), comandos rápidos, estados da bandeja e início automático."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

import pytest

from struturaai.core.settings_schema import defaults, validate_value
from struturaai.shared.hotkeys import MOD_ALT, MOD_CONTROL, parse_hotkey
from struturaai.ui.floating import commands
from struturaai.ui.floating.hotkey import (
    ERROR_HOTKEY_ALREADY_REGISTERED,
    HOTKEY_ID,
    MOD_NOREPEAT,
    WM_HOTKEY,
    GlobalHotkey,
    NullHotkeyApi,
    WindowsHotkeyApi,
)
from struturaai.ui.floating.tray import tray_state
from struturaai.ui.platform_win import MemoryRegistry, StartupEntry


class FakeApi:
    def __init__(self, error: int = 0) -> None:
        self.error = error
        self.calls: list[tuple] = []

    def register(self, hotkey_id, modifiers, vk):
        self.calls.append(("register", hotkey_id, modifiers, vk))
        return self.error

    def unregister(self, hotkey_id):
        self.calls.append(("unregister", hotkey_id))


def test_le_e_normaliza_atalhos():
    hk = parse_hotkey("alt + CTRL + espaço")
    assert (hk.modifiers, hk.vk, hk.text, hk.label) == (MOD_CONTROL | MOD_ALT, 0x20, "Ctrl+Alt+Space",
                                                        "Ctrl+Alt+Espaço")
    assert parse_hotkey("F8").vk == 0x77
    for bad in ("", "Ctrl+Alt", "A", "Shift+A", "Ctrl+A+B", "Ctrl+Nada"):
        with pytest.raises(ValueError):
            parse_hotkey(bad)


def test_configuracoes_do_assistente():
    assert defaults()["assistant.hotkey"] == "Ctrl+Alt+Space"
    assert validate_value("assistant.hotkey", "ctrl+shift+k") == "Ctrl+Shift+K"
    assert validate_value("assistant.window_position", "-1200,40") == "-1200,40"
    for key, value in (("assistant.hotkey", "K"), ("assistant.window_position", "ali")):
        with pytest.raises(ValueError):
            validate_value(key, value)


def test_registra_troca_e_libera(qapp):
    api = FakeApi()
    hk = GlobalHotkey(api)
    assert hk.set("Ctrl+Alt+Space") and hk.registered
    assert api.calls[-1] == ("register", HOTKEY_ID, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, 0x20)
    assert hk.set("Ctrl+Alt+J")
    assert [c[0] for c in api.calls] == ["register", "unregister", "register"]
    assert hk.set("Ctrl+Alt+J", enabled=False) and not hk.registered
    hk.close()
    assert api.calls[-1] == ("unregister", HOTKEY_ID)


def test_atalho_em_uso_avisa(qapp):
    hk = GlobalHotkey(FakeApi(ERROR_HOTKEY_ALREADY_REGISTERED))
    assert not hk.set("Ctrl+Alt+Space")
    assert not hk.registered
    assert "já está em uso" in hk.error and "Ctrl+Alt+Espaço" in hk.error
    hk.close()


@pytest.mark.skipif(sys.platform != "win32", reason="mensagem do Windows")
def test_wm_hotkey_chega_pelo_laco_do_qt(qtbot):
    """Entrega um WM_HOTKEY real na fila desta thread (sem registrar nada no sistema)."""
    hk = GlobalHotkey(NullHotkeyApi())
    user32 = ctypes.windll.user32
    with qtbot.waitSignal(hk.activated, timeout=3000):
        assert user32.PostThreadMessageW(ctypes.windll.kernel32.GetCurrentThreadId(), WM_HOTKEY,
                                         wintypes.WPARAM(HOTKEY_ID), 0)
    hk.close()


@pytest.mark.skipif(sys.platform != "win32", reason="API do Windows")
def test_api_do_windows_detecta_conflito():
    """Combinação improvável, liberada ao final: valida a chamada real e o código de conflito."""
    api = WindowsHotkeyApi()
    modifiers, vk = 0x0001 | 0x0002 | 0x0004 | 0x0008, 0x87     # Ctrl+Alt+Shift+Win+F24
    if api.register(1, modifiers, vk) != 0:
        pytest.skip("combinação de teste ocupada nesta máquina")
    try:
        assert api.register(2, modifiers, vk) == ERROR_HOTKEY_ALREADY_REGISTERED
    finally:
        api.unregister(1)


def test_comandos_rapidos():
    assert commands.resolve("Qual é a próxima entrega?").kind == "send"
    assert commands.resolve("/anotar ligar para o cliente").value == "Anote na memória: ligar para o cliente"
    assert commands.resolve("/Pendências").value == "Quais são minhas pendências de hoje?"
    assert commands.resolve("/abrir Calendário").section == 8
    assert commands.resolve("/buscar Deivis") == commands.Action("search", "Deivis", 2)
    assert commands.resolve("/nova").kind == "new"
    assert commands.resolve("/config").section == 10
    for bad in ("/anotar", "/abrir lua", "/inexistente"):
        assert commands.resolve(bad).kind == "error"
    assert [c["name"] for c in commands.suggestions("/a")] == ["anotar", "abrir"]
    assert commands.suggestions("oi") == [] and commands.suggestions("/anotar x") == []


def test_estado_da_bandeja():
    base = {"core": "ready", "ollama": "connected"}
    assert tray_state(**base) == "ready"
    assert tray_state(**base, streaming=True) == "thinking"
    assert tray_state(**base, listening=True) == "listening"
    assert tray_state(**base, streaming=True, pending=True) == "waiting"
    assert tray_state(**base, done=True) == "done"
    assert tray_state(**base, error=True, streaming=True) == "error"
    assert tray_state(core="ready", ollama="disconnected") == "waiting"
    assert tray_state(core="failed", ollama="connected") == "error"


def test_iniciar_com_o_windows():
    registry = MemoryRegistry()
    entry = StartupEntry(registry)
    assert not entry.enabled()
    entry.set_enabled(True)
    assert entry.enabled() and registry.value.endswith("--minimized") and registry.value.startswith('"')
    entry.set_enabled(False)
    assert not entry.enabled()
