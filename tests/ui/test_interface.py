"""Testes de interface: QML real + Core real + Ollama simulado."""

from __future__ import annotations

import pytest
from fixtures.fake_ollama import FakeOllama
from PySide6.QtCore import QtMsgType, qInstallMessageHandler

from struturaai.ui.app import build

QML_ERRORS = ("TypeError", "ReferenceError", "Unable to assign", "is not a type", "failed to load",
              "Cannot read property", "unavailable")


@pytest.fixture(scope="module")
def runtime(tmp_path_factory, qapp):
    messages: list[str] = []
    qInstallMessageHandler(lambda t, c, m: messages.append(m) if t != QtMsgType.QtDebugMsg else None)
    fake = FakeOllama().start()
    rt = build(["teste"], data_dir=tmp_path_factory.mktemp("ui") / "dados", single_instance=False)
    rt.messages = messages
    rt.fake = fake
    yield rt
    rt.link.shutdown()
    fake.stop()
    qInstallMessageHandler(None)


def qml_errors(rt) -> list[str]:
    return [m for m in rt.messages if any(e in m for e in QML_ERRORS)]


def test_inicia_e_conecta(runtime, qtbot):
    qtbot.waitUntil(lambda: runtime.link.state == "ready", timeout=30000)
    runtime.app_ctrl.setSettings({"ollama.base_url": runtime.fake.url, "ollama.default_model": "qwen3:4b"})
    qtbot.waitUntil(lambda: runtime.ollama.state == "connected", timeout=10000)
    qtbot.waitUntil(lambda: runtime.chat.modelAvailable, timeout=5000)
    assert runtime.ollama.modelNames == ["llama3.2:3b", "qwen3:4b"]
    assert not qml_errors(runtime)


def test_navega_por_todas_as_secoes(runtime, qtbot):
    win = runtime.window()
    for i in range(11):
        win.setProperty("section", i)
        qtbot.wait(80)
    win.setProperty("section", 1)
    assert not qml_errors(runtime), qml_errors(runtime)


def test_tema_claro_e_escuro(runtime, qtbot):
    runtime.app_ctrl.setSetting("ui.theme", "dark")
    qtbot.waitUntil(lambda: runtime.app_ctrl.dark is True, timeout=5000)
    runtime.app_ctrl.setSetting("ui.theme", "light")
    qtbot.waitUntil(lambda: runtime.app_ctrl.dark is False, timeout=5000)
    assert not qml_errors(runtime)


def test_conversa_com_streaming(runtime, qtbot):
    runtime.chat.newConversation()
    assert runtime.chat.send("Olá, StruturaAI")
    msgs = runtime.chat.messages
    qtbot.waitUntil(lambda: msgs.count == 2 and msgs.items[1]["status"] == "complete", timeout=10000)
    assert msgs.items[1]["content"] == "Olá, eu sou o modelo de teste."
    assert msgs.items[1]["model_name"] == "qwen3:4b"
    assert runtime.chat.currentTitle == "Olá, StruturaAI"
    assert runtime.chat.conversations.count == 1
    assert not runtime.chat.streaming
    assert not qml_errors(runtime), qml_errors(runtime)


def test_interromper(runtime, qtbot):
    runtime.fake.word_delay = 0.3
    try:
        assert runtime.chat.send("Fale bastante")
        qtbot.waitUntil(lambda: runtime.chat.streaming, timeout=5000)
        qtbot.waitUntil(lambda: runtime.chat.messages.items[-1]["content"] != "", timeout=5000)
        runtime.chat.stop()
        qtbot.waitUntil(lambda: not runtime.chat.streaming, timeout=5000)
        assert runtime.chat.messages.items[-1]["status"] == "cancelled"
    finally:
        runtime.fake.word_delay = 0.01


def test_troca_de_modelo_mantem_historico(runtime, qtbot):
    before = runtime.chat.messages.count
    runtime.chat.setModel("llama3.2:3b")
    assert runtime.chat.model == "llama3.2:3b"
    assert runtime.chat.send("Continue")
    qtbot.waitUntil(lambda: runtime.chat.messages.count == before + 2
                    and runtime.chat.messages.items[-1]["status"] == "complete", timeout=10000)
    assert runtime.chat.messages.items[-1]["model_name"] == "llama3.2:3b"
    sent = runtime.fake.requests[-1]["body"]["messages"]
    assert any(m["content"] == "Olá, StruturaAI" for m in sent)


def test_core_reinicia_sozinho_e_dados_continuam(runtime, qtbot):
    cid = runtime.chat.currentId
    runtime.link._proc.process.kill()  # simula uma queda do Core
    qtbot.waitUntil(lambda: runtime.link.state != "ready", timeout=10000)
    qtbot.waitUntil(lambda: runtime.link.state == "ready", timeout=30000)
    qtbot.waitUntil(lambda: runtime.chat.conversations.count == 1, timeout=10000)
    runtime.chat.open(cid)
    qtbot.waitUntil(lambda: runtime.chat.messages.count >= 4, timeout=10000)
    assert runtime.chat.messages.items[0]["content"] == "Olá, StruturaAI"
