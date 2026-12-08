"""Voz na interface: QML real + Core real + processo de transcrição e microfone simulados."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from fixtures.fake_ollama import FakeOllama
from PySide6.QtCore import QObject, QtMsgType, Signal, qInstallMessageHandler
from PySide6.QtQml import QQmlExpression, qmlContext
from PySide6.QtQuick import QQuickItem

from struturaai.core.voice import models
from struturaai.core.voice.service import ENV_WORKER_MODULE
from struturaai.ui.app import build

QML_ERRORS = ("TypeError", "ReferenceError", "Unable to assign", "is not a type", "failed to load",
              "Cannot read property", "unavailable", "Binding loop")


class FakeRecorder(QObject):
    level = Signal(float)

    def __init__(self) -> None:
        super().__init__()
        self.recording = False
        self.samples = np.full(16000, 4000, dtype=np.int16)

    def devices(self) -> list[str]:
        return ["Microfone de teste"]

    def start(self, device_name: str = "") -> str:
        self.recording = True
        self.level.emit(0.6)
        return ""

    def stop(self):
        self.recording = False
        return self.samples, 16000

    def abort(self) -> None:
        self.recording = False


@pytest.fixture(scope="module")
def runtime(tmp_path_factory, qapp):
    patch = pytest.MonkeyPatch()
    patch.setenv(ENV_WORKER_MODULE, "fixtures.fake_voice_worker")
    patch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[1]))
    messages: list[str] = []
    qInstallMessageHandler(lambda t, c, m: messages.append(m) if t != QtMsgType.QtDebugMsg else None)
    fake = FakeOllama().start()
    data = tmp_path_factory.mktemp("voz") / "dados"
    patch.setenv("STRUTURAAI_DATA_DIR", str(data))
    rt = build(["teste"], data_dir=data, single_instance=False)
    rt.messages, rt.fake, rt.data = messages, fake, data
    rt.recorder = FakeRecorder()
    rt.recorder.level.connect(rt.voice._on_level)
    rt.voice.recorder = rt.recorder
    rt.toasts = []
    rt.app_ctrl.toast.connect(lambda kind, text: rt.toasts.append((kind, text)))
    yield rt
    rt.link.shutdown()
    fake.stop()
    qInstallMessageHandler(None)
    patch.undo()


def qml_errors(rt) -> list[str]:
    return [m for m in rt.messages if any(e in m for e in QML_ERRORS)]


def item(rt, prop: str) -> QQuickItem:
    return next(o for o in rt.window().findChildren(QQuickItem) if o.property(prop) is not None)


_KEEP: list = []  # o PySide invalida o item se o invólucro da janela for coletado


def button(rt) -> QObject:
    if not _KEEP:
        win = rt.window()
        _KEEP.extend([win, win.findChild(QObject, "voiceButton")])
    return _KEEP[1]


def js(rt, code: str):
    """Avalia uma expressão no contexto do botão (o campo de texto é `target`)."""
    btn = button(rt)
    result = QQmlExpression(qmlContext(btn), btn, code).evaluate()
    return result[0] if isinstance(result, tuple) else result


def composer_text(rt) -> str:
    return js(rt, "target.text")


def behave(rt, **cfg) -> None:
    (rt.data / "cache" / "voice" / "fake_voice.json").write_text(json.dumps(cfg), encoding="utf-8")


def dictate(rt, qtbot, text: str) -> None:
    behave(rt, text=text)
    rt.voice.start("chat")
    assert rt.voice.state == "recording" and rt.recorder.recording
    qtbot.wait(100)  # indicador desenhado
    rt.voice.stop()


def test_sem_modelo_explica_como_instalar(runtime, qtbot):
    qtbot.waitUntil(lambda: runtime.link.state == "ready", timeout=30000)
    runtime.app_ctrl.setSettings({"ollama.base_url": runtime.fake.url, "ollama.default_model": "qwen3:4b"})
    qtbot.waitUntil(lambda: runtime.chat.modelAvailable, timeout=10000)
    qtbot.waitUntil(lambda: bool(runtime.voice.info), timeout=5000)
    runtime.window().setProperty("section", 1)
    assert not runtime.voice.installed
    runtime.voice.start("chat")
    assert runtime.voice.state == "idle" and not runtime.recorder.recording
    assert "struturaai.core.voice.download small" in runtime.voice.info["install_command"]
    assert not qml_errors(runtime), qml_errors(runtime)


def test_transcricao_fica_editavel_antes_de_enviar(runtime, qtbot):
    for name in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt"):
        directory = models.model_dir(runtime.data, "small")
        directory.mkdir(parents=True, exist_ok=True)
        (directory / name).write_bytes(b"x")
    runtime.voice.refresh()
    qtbot.waitUntil(lambda: runtime.voice.installed, timeout=5000)
    before = runtime.chat.messages.count
    dictate(runtime, qtbot, "anotar: ligar para o cliente")
    qtbot.waitUntil(lambda: composer_text(runtime) == "anotar: ligar para o cliente", timeout=30000)
    assert runtime.voice.state == "idle" and runtime.chat.messages.count == before
    assert not list((runtime.data / "cache" / "voice").glob("*.wav"))
    # uma segunda fala é acrescentada ao que já estava no campo
    dictate(runtime, qtbot, "amanhã")
    qtbot.waitUntil(lambda: composer_text(runtime) == "anotar: ligar para o cliente amanhã", timeout=30000)
    js(runtime, "target.clear()")
    assert not qml_errors(runtime), qml_errors(runtime)


def test_enviar_direto(runtime, qtbot):
    runtime.app_ctrl.setSetting("voice.auto_send", True)
    qtbot.waitUntil(lambda: runtime.app_ctrl.settings.get("voice.auto_send") is True, timeout=5000)
    runtime.chat.newConversation()
    button(runtime).setProperty("conversationAtStart", "")
    dictate(runtime, qtbot, "bom dia")
    msgs = runtime.chat.messages
    qtbot.waitUntil(lambda: msgs.count == 2 and msgs.items[1]["status"] == "complete", timeout=30000)
    assert msgs.items[0]["content"] == "bom dia" and composer_text(runtime) == ""
    runtime.app_ctrl.setSetting("voice.auto_send", False)
    assert not qml_errors(runtime), qml_errors(runtime)


def test_cancelar_gravacao_e_transcricao(runtime, qtbot):
    runtime.voice.start("chat")
    runtime.voice.cancel()
    assert runtime.voice.state == "idle" and not runtime.recorder.recording
    behave(runtime, delay=60)
    runtime.voice.start("chat")
    runtime.voice.stop()
    qtbot.waitUntil(lambda: runtime.voice.state == "transcribing", timeout=3000)
    qtbot.wait(400)
    runtime.voice.cancel()
    assert runtime.voice.state == "idle"
    qtbot.waitUntil(lambda: not list((runtime.data / "cache" / "voice").glob("*.wav")), timeout=10000)
    assert composer_text(runtime) == ""
    assert not qml_errors(runtime), qml_errors(runtime)


def test_sair_da_tela_interrompe_a_gravacao(runtime, qtbot):
    runtime.voice.start("chat")
    runtime.window().setProperty("section", 0)
    qtbot.waitUntil(lambda: runtime.voice.state == "idle", timeout=3000)
    assert not runtime.recorder.recording
    runtime.window().setProperty("section", 1)


def test_silencio_nao_e_transcrito(runtime, qtbot):
    runtime.recorder.samples = np.zeros(16000, dtype=np.int16)
    runtime.voice.start("chat")
    runtime.voice.stop()
    qtbot.waitUntil(lambda: runtime.voice.state == "idle", timeout=3000)
    assert "Não captei nenhum som" in runtime.toasts[-1][1]
    runtime.recorder.samples = np.full(16000, 4000, dtype=np.int16)


def test_pagina_de_configuracoes_de_voz(runtime, qtbot):
    win = runtime.window()
    win.setProperty("section", 10)
    qtbot.wait(100)
    screen = item(runtime, "pages")
    screen.setProperty("page", 9)
    qtbot.wait(300)
    assert screen.property("page") == 9
    win.setProperty("section", 1)
    assert not qml_errors(runtime), qml_errors(runtime)


# ---------------------------------------------------------------------- assistente flutuante
def floating_input(rt) -> QObject:
    return rt.engine.rootObjects()[1].findChild(QObject, "floatingInput")


def test_voz_no_assistente_flutuante(runtime, qtbot):
    assistant, voice = runtime.assistant, runtime.voice
    qtbot.waitUntil(lambda: voice.installed, timeout=5000)
    runtime.app_ctrl.setSetting("voice.auto_send", False)
    qtbot.waitUntil(lambda: runtime.app_ctrl.settings.get("voice.auto_send") is False, timeout=5000)
    assistant.show()
    field, composer = floating_input(runtime), composer_text(runtime)
    behave(runtime, text="anote isso para mim")
    voice.start("floating")
    assert voice.state == "recording" and assistant.state == "listening"
    qtbot.wait(100)
    voice.stop()
    qtbot.waitUntil(lambda: field.property("text") == "anote isso para mim", timeout=15000)
    assert composer_text(runtime) == composer          # o campo do painel não muda
    assert assistant.state != "listening"
    field.setProperty("text", "")

    voice.start("floating")                            # esconder a janela cancela a gravação
    assistant.hide()
    qtbot.waitUntil(lambda: voice.state == "idle", timeout=3000)
    assert not runtime.recorder.recording
    assert not qml_errors(runtime), qml_errors(runtime)


def test_envio_direto_pelo_assistente(runtime, qtbot):
    runtime.app_ctrl.setSetting("voice.auto_send", True)
    qtbot.waitUntil(lambda: runtime.app_ctrl.settings.get("voice.auto_send") is True, timeout=5000)
    chat, before = runtime.floating_chat, runtime.chat.messages.count
    runtime.assistant.show()
    chat.newConversation()
    behave(runtime, text="qual é a próxima entrega")
    runtime.voice.start("floating")
    runtime.voice.stop()
    qtbot.waitUntil(lambda: chat.messages.count == 2 and chat.messages.items[1]["status"] == "complete",
                    timeout=15000)
    assert chat.messages.items[0]["content"] == "qual é a próxima entrega"
    assert runtime.chat.messages.count == before
    runtime.assistant.hide()
    runtime.app_ctrl.setSetting("voice.auto_send", False)
    assert not qml_errors(runtime), qml_errors(runtime)

