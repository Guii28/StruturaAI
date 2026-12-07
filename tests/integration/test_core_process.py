"""Testes de integração com o processo Core real (named pipe, SQLite, Ollama simulado)."""

from __future__ import annotations

import queue
import time

import pytest

from struturaai.shared.core_launcher import launch_core
from struturaai.shared.ipc.client import RpcClient
from struturaai.shared.ipc.protocol import RpcError
from struturaai.shared.ipc.transport import connect


class Core:
    def __init__(self, data_dir):
        self.events: queue.Queue = queue.Queue()
        self.proc = launch_core(data_dir)
        self.client = RpcClient(self.proc.pipe, self.proc.authkey,
                                on_event=lambda s, n, d: self.events.put((n, d)))
        self.client.connect()

    def call(self, method, params=None, timeout=15):
        return self.client.call(method, params, timeout)

    def wait_event(self, name, pred=lambda d: True, timeout=10):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                n, d = self.events.get(timeout=0.2)
            except queue.Empty:
                continue
            if n == name and pred(d):
                return d
        raise AssertionError(f"evento {name} não chegou")

    def stop(self):
        try:
            self.call("system.shutdown")
        except Exception:  # noqa: BLE001
            pass
        self.client.close()
        try:
            self.proc.process.wait(10)
        except Exception:  # noqa: BLE001
            self.proc.process.kill()


@pytest.fixture
def core_factory(tmp_path):
    cores = []

    def make():
        c = Core(tmp_path / "dados")
        cores.append(c)
        return c

    yield make
    for c in cores:
        c.stop()


def _connect_ollama(core, url):
    core.call("settings.set", {"values": {"ollama.base_url": url}})
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        st = core.call("ollama.status")
        if st["status"]["state"] == "connected" and st["models"]:
            return st
        time.sleep(0.1)
    raise AssertionError("Ollama simulado não conectou")


def test_autenticacao_obrigatoria(core_factory):
    core = core_factory()
    with pytest.raises(Exception):  # noqa: B017 - chave errada é recusada no handshake
        connect(core.proc.pipe, b"chave-errada-com-32-bytes-000000")
    assert core.call("system.ping")["pong"] is True


def test_conversa_streaming_persistencia_e_reinicio(core_factory, fake_ollama):
    core = core_factory()
    st = _connect_ollama(core, fake_ollama.url)
    assert [m["name"] for m in st["models"]] == ["llama3.2:3b", "qwen3:4b"]
    core.call("settings.set", {"values": {"ollama.default_model": "qwen3:4b"}})

    r = core.call("chat.send", {"text": "Oi, tudo bem?"})
    cid = r["conversation_id"]
    deltas = []
    done = None
    deadline = time.monotonic() + 10
    while done is None and time.monotonic() < deadline:
        n, d = core.events.get(timeout=5)
        if n == "chat.delta":
            deltas.append(d["content"])
        if n == "chat.done":
            done = d
    assert "".join(deltas) == "Olá, eu sou o modelo de teste."
    assert done["message"]["status"] == "complete" and done["message"]["model"] == "qwen3:4b"
    conv = core.call("conversations.list")[0]
    assert conv["title"] == "Oi, tudo bem?"

    # Troca de modelo no meio da conversa: o histórico vai junto para o novo modelo.
    core.call("chat.send", {"conversation_id": cid, "text": "E agora?", "model": "llama3.2:3b"})
    core.wait_event("chat.done")
    sent = fake_ollama.requests[-1]["body"]
    assert sent["model"] == "llama3.2:3b"
    assert [m["content"] for m in sent["messages"] if m["role"] != "system"] == [
        "Oi, tudo bem?", "Olá, eu sou o modelo de teste.", "E agora?"]

    # Reinício do Core: tudo continua lá.
    core.stop()
    core2 = core_factory()
    msgs = core2.call("conversations.messages", {"id": cid})
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]
    assert msgs[1]["model"] == "qwen3:4b" and msgs[3]["model"] == "llama3.2:3b"
    assert core2.call("settings.get")["ollama.default_model"] == "qwen3:4b"


def test_interromper_geracao(core_factory, fake_ollama):
    fake_ollama.word_delay = 0.3
    core = core_factory()
    _connect_ollama(core, fake_ollama.url)
    r = core.call("chat.send", {"text": "Conte uma história longa", "model": "qwen3:4b"})
    core.wait_event("chat.delta")
    assert core.call("chat.cancel", {"stream_id": r["stream_id"]})["cancelled"] is True
    done = core.wait_event("chat.done")
    assert done["message"]["status"] == "cancelled"
    assert 0 < len(done["message"]["content"]) < len("Olá, eu sou o modelo de teste.")


def test_ollama_cai_e_volta_e_novo_modelo_aparece(core_factory, fake_ollama):
    core = core_factory()
    _connect_ollama(core, fake_ollama.url)
    port = fake_ollama.port
    fake_ollama.stop()
    core.call("ollama.refresh")
    assert core.call("ollama.status")["status"]["state"] == "disconnected"
    with pytest.raises(RpcError, match="Ollama"):
        core.call("chat.send", {"text": "oi", "model": "qwen3:4b"})

    fake_ollama.models.append("gemma3:4b")
    fake_ollama.start(port)
    core.call("ollama.refresh")
    st = core.call("ollama.status")
    assert st["status"]["state"] == "connected"
    assert "gemma3:4b" in [m["name"] for m in st["models"]]


def test_erros_de_validacao(core_factory, fake_ollama):
    core = core_factory()
    _connect_ollama(core, fake_ollama.url)
    with pytest.raises(RpcError, match="não está instalado"):
        core.call("chat.send", {"text": "oi", "model": "inexistente:1b"})
    with pytest.raises(RpcError, match="vazia"):
        core.call("chat.send", {"text": "   "})
    with pytest.raises(RpcError, match="desconhecida"):
        core.call("settings.set", {"values": {"x.y": 1}})
    with pytest.raises(RpcError, match="Método desconhecido"):
        core.call("nao.existe")


def test_backup_manual(core_factory):
    core = core_factory()
    info = core.call("backup.create")
    assert info["reason"] == "manual"
    assert core.call("backup.list")[0]["name"] == info["name"]


def test_core_encerra_se_a_interface_morrer(tmp_path):
    """O Core observa o processo pai; aqui simulamos com um pai intermediário que é morto."""
    import subprocess
    import sys

    script = (
        "import sys, time; from pathlib import Path;"
        "from struturaai.shared.core_launcher import launch_core;"
        "c = launch_core(Path(sys.argv[1])); print(c.pid, flush=True); time.sleep(60)"
    )
    parent = subprocess.Popen([sys.executable, "-c", script, str(tmp_path / "d")], stdout=subprocess.PIPE, text=True)
    core_pid = int(parent.stdout.readline())
    time.sleep(1.5)
    parent.kill()
    parent.wait()
    deadline = time.monotonic() + 10
    import ctypes

    k = ctypes.windll.kernel32
    while time.monotonic() < deadline:
        h = k.OpenProcess(0x1000, False, core_pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return
        code = ctypes.c_ulong()
        k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        if code.value != 259:  # STILL_ACTIVE
            return
        time.sleep(0.2)
    raise AssertionError("o Core ficou órfão")
