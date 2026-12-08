"""Assistente de desktop: QML real + Core real + Ollama simulado (sem tocar no Windows)."""

from __future__ import annotations

import pytest
from fixtures.fake_ollama import FakeOllama
from PySide6.QtCore import QObject, Qt, QtMsgType, qInstallMessageHandler
from PySide6.QtQuick import QQuickItem

from struturaai.ui.app import build

QML_ERRORS = ("TypeError", "ReferenceError", "Unable to assign", "is not a type", "failed to load",
              "Cannot read property", "unavailable", "Binding loop")


@pytest.fixture(scope="module")
def runtime(tmp_path_factory, qapp):
    messages: list[str] = []
    qInstallMessageHandler(lambda t, c, m: messages.append(m) if t != QtMsgType.QtDebugMsg else None)
    fake = FakeOllama().start()
    rt = build(["teste"], data_dir=tmp_path_factory.mktemp("floating") / "dados", single_instance=False)
    rt.messages = messages
    rt.fake = fake
    yield rt
    rt.assistant.close()
    rt.link.shutdown()
    rt.window().hide()
    fake.stop()
    qInstallMessageHandler(None)


def qml_errors(rt) -> list[str]:
    return [m for m in rt.messages if any(e in m for e in QML_ERRORS)]


def floating(rt):
    return rt.engine.rootObjects()[1]


def test_conecta_e_registra_o_atalho(runtime, qtbot):
    qtbot.waitUntil(lambda: runtime.link.state == "ready", timeout=30000)
    runtime.app_ctrl.setSettings({"ollama.base_url": runtime.fake.url, "ollama.default_model": "qwen3:4b"})
    qtbot.waitUntil(lambda: runtime.ollama.state == "connected", timeout=10000)
    qtbot.waitUntil(lambda: runtime.assistant.hotkeyActive, timeout=5000)
    assert runtime.assistant.hotkeyLabel == "Ctrl+Alt+Espaço"
    qtbot.waitUntil(lambda: runtime.assistant.state == "ready", timeout=5000)
    assert not floating(runtime).isVisible()
    assert not qml_errors(runtime), qml_errors(runtime)


def test_abre_e_fecha(runtime, qtbot):
    win = floating(runtime)
    assert win.flags() & Qt.WindowType.WindowStaysOnTopHint
    runtime.assistant.show()
    qtbot.waitUntil(win.isVisible, timeout=3000)
    screen = win.screen().availableGeometry()
    assert abs((win.x() + win.width() / 2) - screen.center().x()) <= 2      # centralizada
    assert win.y() < screen.y() + screen.height() / 3                       # perto do topo
    qtbot.waitUntil(win.isActive, timeout=3000)
    qtbot.keyClick(win, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: not win.isVisible(), timeout=3000)
    runtime.assistant._hotkey.activated.emit()                              # como o atalho global
    qtbot.waitUntil(win.isVisible, timeout=3000)
    runtime.assistant.hide()
    assert not qml_errors(runtime), qml_errors(runtime)


def test_conversa_sem_mexer_no_painel(runtime, qtbot):
    assistant, chat = runtime.assistant, runtime.floating_chat
    assistant.show()
    states: list[str] = []
    assistant.changed.connect(lambda: states.append(assistant.state))
    assert assistant.submit("Olá pelo assistente")
    qtbot.waitUntil(lambda: chat.messages.count == 2 and chat.messages.items[1]["status"] == "complete",
                    timeout=10000)
    qtbot.wait(200)
    assert chat.messages.items[1]["content"] == "Olá, eu sou o modelo de teste."
    assert chat.messages.items[1]["model_name"] == "qwen3:4b"
    assert "thinking" in states and assistant.state == "done"
    assert runtime.chat.currentId == "" and runtime.chat.messages.count == 0    # painel intacto
    assert floating(runtime).height() > 150
    assert not qml_errors(runtime), qml_errors(runtime)


def test_interromper_e_nova_conversa(runtime, qtbot):
    chat = runtime.floating_chat
    runtime.fake.word_delay = 0.3
    try:
        assert runtime.assistant.submit("Fale bastante")
        qtbot.waitUntil(lambda: chat.streaming and chat.messages.items[-1]["content"] != "", timeout=5000)
        chat.stop()
        qtbot.waitUntil(lambda: not chat.streaming, timeout=5000)
        assert chat.messages.items[-1]["status"] == "cancelled"
    finally:
        runtime.fake.word_delay = 0.01
    assert runtime.assistant.submit("/nova")
    assert chat.messages.count == 0


def test_comandos_e_painel(runtime, qtbot):
    assistant, main = runtime.assistant, runtime.window()
    assistant.show()
    inp = floating(runtime).findChild(QObject, "floatingInput")
    inp.setProperty("text", "/a")
    qtbot.wait(150)
    inp.setProperty("text", "")
    assert not assistant.submit("/naoexiste")
    notice = floating(runtime).findChild(QObject, "floatingNotice")
    qtbot.waitUntil(lambda: "desconhecido" in notice.property("text"), timeout=2000)
    assert assistant.submit("/abrir memória")
    assert main.property("section") == 2 and not floating(runtime).isVisible()
    assert assistant.submit("/buscar Deivis")
    assert runtime.memory.query == "Deivis"
    assistant.openSettings()
    assert main.property("section") == 10
    assert not qml_errors(runtime), qml_errors(runtime)


def test_abrir_no_painel_leva_a_mesma_conversa(runtime, qtbot):
    chat = runtime.floating_chat
    assert runtime.assistant.submit("Continue no painel")
    qtbot.waitUntil(lambda: chat.currentId != "" and not chat.streaming
                    and chat.messages.items[-1]["status"] == "complete", timeout=10000)
    runtime.assistant.openConversationInMain()
    qtbot.waitUntil(lambda: runtime.chat.currentId == chat.currentId, timeout=5000)
    assert runtime.window().property("section") == 1


def test_lembra_a_posicao(runtime, qtbot):
    assistant, win = runtime.assistant, floating(runtime)
    assistant.show()
    win.setPosition(120, 90)
    qtbot.waitUntil(lambda: runtime.app_ctrl.settings.get("assistant.window_position") == "120,90", timeout=5000)
    assistant.hide()
    win.setPosition(0, 0)
    assistant.show()
    assert (win.x(), win.y()) == (120, 90)
    assistant.resetPosition()
    qtbot.waitUntil(lambda: runtime.app_ctrl.settings.get("assistant.window_position") == "", timeout=5000)
    assert (win.x(), win.y()) != (120, 90)
    assistant.hide()


def test_tela_de_configuracoes_troca_atalho_e_inicializacao(runtime, qtbot):
    assistant, main = runtime.assistant, runtime.window()
    main.setProperty("section", 10)
    screen = next(o for o in main.findChildren(QQuickItem) if o.property("pages") is not None)
    screen.setProperty("page", 9)
    qtbot.wait(200)
    assistant.beginCapture()
    assert not assistant.hotkeyActive
    mods = (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier).value
    assert not assistant.captureKey(Qt.Key.Key_Control.value, mods, 0x11)    # só modificador: continua esperando
    assert assistant.captureKey(Qt.Key.Key_K.value, mods, 0x4B)
    qtbot.waitUntil(lambda: runtime.app_ctrl.settings.get("assistant.hotkey") == "Ctrl+Shift+K", timeout=5000)
    assert assistant.hotkeyActive and assistant.hotkeyLabel == "Ctrl+Shift+K"
    assistant.tray.menu_actions["startup"].trigger()
    assert assistant.startupEnabled and assistant.tray.menu_actions["startup"].isChecked()
    assistant.setStartup(False)
    assert not assistant.tray.menu_actions["startup"].isChecked()
    assert [a.text() for a in assistant.tray.menu.actions() if a.text()] == [
        "Abrir StruturaAI", "Abrir assistente", "Nova conversa", "Configurações",
        "Iniciar com o Windows", "Encerrar"]
    main.setProperty("section", 1)
    assert not qml_errors(runtime), qml_errors(runtime)


def test_mesma_conversa_no_painel_e_no_assistente(runtime, qtbot):
    chat = runtime.floating_chat
    runtime.chat.open(chat.currentId)
    qtbot.waitUntil(lambda: runtime.chat.messages.count == chat.messages.count > 0, timeout=5000)
    before = runtime.chat.messages.count
    assert runtime.assistant.submit("Mais uma pergunta")
    qtbot.waitUntil(lambda: runtime.chat.messages.count == before + 2
                    and runtime.chat.messages.items[-1]["status"] == "complete", timeout=10000)
    assert runtime.chat.messages.items[-2]["content"] == "Mais uma pergunta"


def test_nao_sai_da_tela(runtime, qtbot):
    win = floating(runtime)
    runtime.assistant.show()
    area = win.screen().availableGeometry()
    win.setPosition(area.x() + area.width() - 20, area.y() + area.height() - 20)
    runtime.assistant._keep_on_screen()
    assert win.x() + win.width() <= area.x() + area.width()
    assert win.y() + win.height() <= area.y() + area.height()
    runtime.assistant.resetPosition()
    runtime.assistant.hide()


def test_atalho_ocupado_na_captura_mantem_o_anterior(runtime, qtbot, monkeypatch):
    assistant = runtime.assistant
    before = runtime.app_ctrl.settings["assistant.hotkey"]
    monkeypatch.setattr(assistant._hotkey._api, "register",
                        lambda _id, _mods, vk: 1409 if vk == 0x4A else 0)
    assistant.beginCapture()
    assert not assistant.captureKey(Qt.Key.Key_J.value, Qt.KeyboardModifier.ControlModifier.value, 0x4A)
    assert assistant.hotkeyActive and runtime.app_ctrl.settings["assistant.hotkey"] == before


def test_estados_de_erro_e_confirmacao(runtime, qtbot):
    runtime.fake.fail_chat_with = "falha simulada"
    try:
        runtime.floating_chat.newConversation()
        assert runtime.assistant.submit("Vai falhar")
        qtbot.waitUntil(lambda: runtime.assistant.state == "error", timeout=10000)
    finally:
        runtime.fake.fail_chat_with = None
    runtime.assistant.show()                       # ver a janela limpa o aviso de erro
    assert runtime.assistant.state == "ready"
    runtime.assistant.setListening(True)
    assert runtime.assistant.state == "listening"
    runtime.assistant.setListening(False)
    runtime.assistant.hide()


def test_fechar_o_painel_mantem_o_assistente(runtime, qtbot):
    assistant = runtime.assistant
    quits: list[bool] = []
    original, assistant._quit = assistant._quit, lambda: quits.append(True)
    try:
        assistant.tray.available = True             # como numa área de trabalho real
        runtime.window().close()
        qtbot.wait(100)
        assert not runtime.window().isVisible() and not quits
        assistant.show()
        assert floating(runtime).isVisible()
        assistant.openMain()
        assert runtime.window().isVisible()
        assistant.tray.available = False            # sem bandeja, fechar encerra o programa
        runtime.window().close()
        qtbot.waitUntil(lambda: quits == [True], timeout=2000)
    finally:
        assistant._quit = original
        assistant.tray.available = False
    assert not qml_errors(runtime), qml_errors(runtime)
