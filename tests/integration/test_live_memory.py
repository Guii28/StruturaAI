"""Memória com o Ollama REAL: extração estruturada em português, embeddings, busca por significado
e uso da memória numa resposta. Rodar com: uv run pytest -m live -k memoria

Modelo de extração: STRUTURAAI_LIVE_MEMORY_MODEL (padrão qwen3.5:4b, se instalado).
Não instala nem baixa nada: sem o modelo ou sem embeddings, o teste é pulado.
"""

from __future__ import annotations

import os
import time

import httpx
import pytest
from tests_helpers import Core

pytestmark = pytest.mark.live

OLLAMA = "http://127.0.0.1:11434"


def _models() -> dict[str, list[str]]:
    try:
        tags = httpx.get(f"{OLLAMA}/api/tags", timeout=3).json()["models"]
    except httpx.HTTPError:
        pytest.skip("Ollama real não está rodando")
    out = {}
    for m in tags:
        out[m["name"]] = httpx.post(f"{OLLAMA}/api/show", json={"model": m["name"]}, timeout=30).json().get(
            "capabilities", [])
    return out


def _wait(pred, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        v = pred()
        if v:
            return v
        time.sleep(0.5)
    raise AssertionError("tempo esgotado")


def test_memoria_real_extracao_vetores_e_resposta(tmp_path):
    models = _models()
    chat_model = os.environ.get("STRUTURAAI_LIVE_MEMORY_MODEL", "qwen3.5:4b")
    if chat_model not in models:
        pytest.skip(f"{chat_model} não está instalado")
    if not any("embedding" in c for c in models.values()):
        pytest.skip("nenhum modelo de embeddings instalado")
    core = Core(tmp_path / "d")
    try:
        core.call("settings.set", {"values": {"ollama.base_url": OLLAMA, "ollama.default_model": chat_model,
                                              "ai.auto_routing": False, "ollama.num_ctx": 4096}})
        _wait(lambda: core.call("ollama.status")["status"]["state"] == "connected", 20)
        t0 = time.monotonic()
        r = core.call("chat.send", {"text": "Anota aí: o Deivis Souza é dono da Clínica Sorriso, em Curitiba. "
                                            "Ele prefere reuniões pela manhã e o telefone dele é (41) 99876-5432."})
        core.wait_event("chat.done", lambda d: d["stream_id"] == r["stream_id"], timeout=300)
        ev = core.wait_event("memory.changed", lambda d: d["reason"] == "extracted", timeout=300)
        t_extract = time.monotonic() - t0
        names = {n["title"] for n in core.call("memory.list")}
        print(f"\nextração em {t_extract:.1f}s: {ev['summary']} | cadastros: {sorted(names)}")
        assert any("Deivis" in n for n in names)
        assert any("Sorriso" in n for n in names)
        deivis = next(n for n in core.call("memory.list", {"types": ["person"]}) if "Deivis" in n["title"])
        detail = core.call("memory.node.get", {"id": deivis["id"]})
        facts = [f["text"] for f in detail["facts"]]
        print("fatos:", facts)
        print("relações:", [(x["label"], x["other_title"]) for x in detail["relations"]])
        assert any("manhã" in f.lower() for f in facts)
        assert any("99876" in f for f in facts)
        # vetores com o modelo de embeddings real
        _wait(lambda: (s := core.call("memory.stats")["index"])["indexed"] >= s["total"] > 0, 180)
        # busca por significado, sem as mesmas palavras
        hits = core.call("memory.search", {"query": "qual o melhor horário para marcar com ele?"})
        print("busca:", [(h["text"] or h["title"], h["why"]) for h in hits[:5]])
        assert any("manhã" in (h["text"] or "").lower() for h in hits[:5])
        # a resposta usa a memória numa conversa nova
        r2 = core.call("chat.send", {"text": "Em que horário o Deivis prefere fazer reuniões?"})
        msg = core.wait_event("chat.done", lambda d: d["stream_id"] == r2["stream_id"], timeout=300)["message"]
        print("resposta:", msg["content"][:300], "| fontes:", [s["label"] for s in msg["meta"].get("sources", [])])
        assert msg["meta"].get("sources")
        assert "manh" in msg["content"].lower()
    finally:
        core.stop()
