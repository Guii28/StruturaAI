"""Testes contra o Ollama REAL desta máquina. Rodar com: uv run pytest -m live

Usa o menor modelo de conversa instalado. Não instala nem baixa nada.
"""

from __future__ import annotations

import time

import httpx
import pytest
from tests_helpers import Core  # noqa: F401  (ver conftest)

pytestmark = pytest.mark.live

OLLAMA = "http://127.0.0.1:11434"


def _smallest_chat_model() -> str:
    try:
        tags = httpx.get(f"{OLLAMA}/api/tags", timeout=3).json()["models"]
    except httpx.HTTPError:
        pytest.skip("Ollama real não está rodando")
    chat = []
    for m in tags:
        caps = httpx.post(f"{OLLAMA}/api/show", json={"model": m["name"]}, timeout=30).json().get("capabilities", [])
        if "completion" in caps:
            chat.append((m["size"], m["name"]))
    if not chat:
        pytest.skip("nenhum modelo de conversa instalado")
    return min(chat)[1]


def test_conversa_real_com_streaming_e_reinicio(tmp_path):
    model = _smallest_chat_model()
    core = Core(tmp_path / "d")
    try:
        core.call("settings.set", {"values": {"ollama.base_url": OLLAMA, "ollama.default_model": model,
                                              "ollama.temperature": 0.0, "ollama.num_ctx": 2048}})
        deadline = time.monotonic() + 15
        while core.call("ollama.status")["status"]["state"] != "connected" and time.monotonic() < deadline:
            time.sleep(0.2)
        r = core.call("chat.send", {"text": "Responda apenas com a palavra: azul"})
        core.wait_event("chat.delta", timeout=180)
        done = core.wait_event("chat.done", timeout=300)
        assert done["message"]["status"] == "complete", done["message"]["error"]
        assert done["message"]["content"].strip()
        assert done["message"]["token_out"] and done["message"]["token_out"] > 0
        cid = r["conversation_id"]
    finally:
        core.stop()
    core2 = Core(tmp_path / "d")
    try:
        msgs = core2.call("conversations.messages", {"id": cid})
        assert [m["role"] for m in msgs] == ["user", "assistant"] and msgs[1]["model"] == model
    finally:
        core2.stop()


def test_ferramentas_com_modelo_real(tmp_path):
    """O modelo real chama uma ferramenta interna (renomear a conversa) e a ação fica auditada."""
    model = "qwen3.5:4b"
    try:
        names = [m["name"] for m in httpx.get(f"{OLLAMA}/api/tags", timeout=3).json()["models"]]
    except httpx.HTTPError:
        pytest.skip("Ollama real não está rodando")
    if model not in names:
        pytest.skip(f"{model} não instalado")
    core = Core(tmp_path / "d")
    try:
        core.call("settings.set", {"values": {"ollama.base_url": OLLAMA, "ollama.default_model": model}})
        deadline = time.monotonic() + 15
        while core.call("ollama.status")["status"]["state"] != "connected" and time.monotonic() < deadline:
            time.sleep(0.2)
        r = core.call("chat.send", {"text": "Renomeie esta conversa para: Planejamento de vídeos de dezembro"})
        done = core.wait_event("chat.done", lambda d: d["stream_id"] == r["stream_id"], timeout=300)
        msg = done["message"]
        assert msg["status"] == "complete", msg["error"]
        assert msg["function"] == "organization"
        tools = msg["meta"].get("tools") or []
        assert any(t["name"] == "renomear_conversa" and t["status"] == "done" for t in tools), tools
        conv = next(c for c in core.call("conversations.list") if c["id"] == r["conversation_id"])
        assert "dezembro" in conv["title"].lower()
        assert core.call("actions.list")[0]["requested_by"] == "ai"
    finally:
        core.stop()
