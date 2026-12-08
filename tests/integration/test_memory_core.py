"""Fase 3: memória de ponta a ponta no Core real (processo separado) com Ollama simulado.

Extração automática em segundo plano, vetores, uso da memória no chat com fontes, permissões,
correção manual com prioridade, desfazer, mesclagem e persistência após reiniciar.
"""

from __future__ import annotations

import time

import pytest
from tests_helpers import Core

from struturaai.shared.ipc.protocol import RpcError

EMBED = "nomic-embed-text:latest"

DEIVIS = {
    "relevante": True,
    "entidades": [{"nome": "Deivis Souza", "tipo": "pessoa", "descricao": "Dono da Clínica Sorriso"},
                  {"nome": "Clínica Sorriso", "tipo": "empresa", "descricao": "Clínica odontológica"}],
    "fatos": [{"tipo": "preferencia", "sujeito": "Deivis Souza", "texto": "Deivis prefere reuniões pela manhã.",
               "chave": "preferencia_horario", "confianca": 0.9, "data": ""},
              {"tipo": "contato", "sujeito": "Deivis Souza", "texto": "O telefone do Deivis é 41 9999-0000.",
               "chave": "telefone", "confianca": 0.95, "data": ""}],
    "relacoes": [{"origem": "Deivis Souza", "relacao": "trabalha_em", "destino": "Clínica Sorriso"}],
}
NOVO_TELEFONE = {
    "relevante": True, "entidades": [{"nome": "Deivis", "tipo": "pessoa", "descricao": ""}],
    "fatos": [{"tipo": "contato", "sujeito": "Deivis", "texto": "O telefone do Deivis é 41 8888-1111.",
               "chave": "telefone", "confianca": 0.9, "data": ""}], "relacoes": [],
}


def _wait_connected(c):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        st = c.call("ollama.status")
        if st["status"]["state"] == "connected" and st["models"]:
            return
        time.sleep(0.1)
    raise AssertionError("Ollama simulado não conectou")


@pytest.fixture
def fake(fake_ollama):
    fake_ollama.models = ["qwen3:4b", EMBED]
    fake_ollama.extractions = {"Clínica Sorriso": DEIVIS, "mudou de telefone": NOVO_TELEFONE}
    return fake_ollama


def _start(data_dir, fake):
    c = Core(data_dir)
    c.call("settings.set", {"values": {"ollama.base_url": fake.url, "ollama.default_model": "qwen3:4b",
                                       "ai.auto_routing": False}})
    _wait_connected(c)
    return c


@pytest.fixture
def core(tmp_path, fake):
    c = _start(tmp_path / "dados", fake)
    yield c
    c.stop()


def _chat(core, text, **kw):
    r = core.call("chat.send", {"text": text, **kw})
    return r, core.wait_event("chat.done", lambda d: d["stream_id"] == r["stream_id"], timeout=15)["message"]


def _extracted(core, timeout=15):
    return core.wait_event("memory.changed", lambda d: d["reason"] == "extracted", timeout=timeout)


def _wait(pred, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        v = pred()
        if v:
            return v
        time.sleep(0.2)
    raise AssertionError("condição não atingida")


def _person(core, name="Deivis"):
    return next(n for n in core.call("memory.list", {"types": ["person"]}) if name in n["title"])


def test_extracao_automatica_grafo_e_origem(core):
    r, _ = _chat(core, "Anota aí: o Deivis Souza é dono da Clínica Sorriso, prefere reuniões pela manhã e o "
                       "telefone dele é 41 9999-0000.")
    ev = _extracted(core)
    assert "Deivis Souza" in ev["summary"]
    deivis = _person(core)
    detail = core.call("memory.node.get", {"id": deivis["id"]})
    assert {f["text"] for f in detail["facts"]} == {"Deivis prefere reuniões pela manhã.",
                                                    "O telefone do Deivis é 41 9999-0000."}
    assert (detail["relations"][0]["label"] == "trabalha em"
            and detail["relations"][0]["other_title"] == "Clínica Sorriso")
    # origem: a mensagem e a conversa de onde veio
    prov = detail["provenance"]
    assert prov and prov[0]["conversation_id"] == r["conversation_id"] and "Clínica Sorriso" in prov[0]["text"]
    assert detail["conversations"][0]["other_id"] == r["conversation_id"]
    # grafo: vizinhança da pessoa
    g = core.call("memory.graph", {"center": deivis["id"], "depth": 1})
    assert {n["label"] for n in g["nodes"]} >= {"Deivis Souza", "Clínica Sorriso"}
    # a extração ficou no histórico de ações
    acts = core.call("actions.list")
    assert any(a["tool"] == "memoria_automatica" and a["can_undo"] for a in acts)


def test_memoria_usada_no_chat_com_fontes_e_vetores(core, fake):
    _chat(core, "O Deivis Souza é dono da Clínica Sorriso e prefere reuniões pela manhã.")
    _extracted(core)
    # a manutenção gera os vetores em segundo plano
    _wait(lambda: (s := core.call("memory.stats")["index"])["indexed"] >= s["total"] > 0)
    assert core.call("memory.stats")["index"]["model"] == EMBED
    _, msg = _chat(core, "Qual horário o Deivis prefere para reuniões?")
    labels = {s["label"] for s in msg["meta"]["sources"]}
    assert "Deivis Souza" in labels
    last = [x for x in fake.requests if x["path"] == "/api/chat" and x["body"].get("stream")][-1]
    system = last["body"]["messages"][0]["content"]
    assert "Deivis prefere reuniões pela manhã." in system and "[1]" in system
    assert core.call("memory.sources", {"message_id": msg["id"]})
    # busca híbrida pela interface
    hits = core.call("memory.search", {"query": "reuniões de manhã"})
    assert hits[0]["text"] == "Deivis prefere reuniões pela manhã."
    # embeddings usam o prefixo de consulta do nomic
    emb = [x for x in fake.requests if x["path"] == "/api/embed"]
    assert any(i.startswith("search_query: ") for x in emb for i in x["body"]["input"])
    assert any(i.startswith("search_document: ") for x in emb for i in x["body"]["input"])


def test_correcao_manual_nunca_e_sobrescrita(core):
    _chat(core, "O Deivis Souza é dono da Clínica Sorriso.")
    _extracted(core)
    deivis = _person(core)
    tel = next(f for f in core.call("memory.node.get", {"id": deivis["id"]})["facts"] if "telefone" in f["text"])
    core.call("memory.fact.update", {"id": tel["id"], "values": {"text": "O telefone do Deivis é 41 7777-7777."}})
    _chat(core, "O Deivis mudou de telefone, agora é 41 8888-1111.")
    _extracted(core)
    facts = core.call("memory.node.get", {"id": deivis["id"]})["facts"]
    active = [f["text"] for f in facts if f["status"] == "active" and "telefone" in f["text"]]
    assert active == ["O telefone do Deivis é 41 7777-7777."]
    review = core.call("memory.review.list")
    assert [f["text"] for f in review] == ["O telefone do Deivis é 41 8888-1111."]
    core.call("memory.fact.review", {"id": review[0]["id"], "accept": False})
    assert core.call("memory.review.list") == []


def test_permissoes_da_memoria(core):
    core.call("permissions.set", {"category": "salvar_memoria", "mode": "block"})
    _chat(core, "O Deivis Souza é dono da Clínica Sorriso.")
    time.sleep(1.5)
    assert core.call("memory.list") == []
    core.call("permissions.set", {"category": "salvar_memoria", "mode": "confirm"})
    _chat(core, "Repetindo: o Deivis Souza é dono da Clínica Sorriso.")
    _extracted(core)
    review = core.call("memory.review.list")
    assert len(review) == 2 and all(f["status"] == "suggested" for f in review)
    core.call("memory.fact.review", {"id": review[0]["id"], "accept": True})
    assert core.call("memory.node.get", {"id": review[0]["id"]})["memory"]["verified"] is True


def test_desfazer_extracao_e_exclusao(core):
    _chat(core, "O Deivis Souza é dono da Clínica Sorriso.")
    _extracted(core)
    op = next(a for a in core.call("actions.list") if a["tool"] == "memoria_automatica")
    core.call("actions.undo", {"operation_id": op["id"]})
    assert core.call("memory.list") == []
    # exclusão manual de um cadastro também pode ser desfeita
    n = core.call("memory.node.create", {"type": "project", "title": "Site novo"})
    res = core.call("memory.node.delete", {"id": n["id"]})
    assert core.call("memory.list") == []
    core.call("actions.undo", {"operation_id": res["operation_id"]})
    assert [x["title"] for x in core.call("memory.list")] == ["Site novo"]


def test_mesclar_cadastros_pela_interface(core):
    a = core.call("memory.node.create", {"type": "person", "title": "Carlos Lima"})
    b = core.call("memory.node.create", {"type": "person", "title": "Carlinhos"})
    core.call("memory.fact.create", {"subject_id": b["id"], "kind": "fact", "text": "Carlinhos joga bola."})
    res = core.call("memory.merge", {"keep": a["id"], "merge": b["id"]})
    detail = core.call("memory.node.get", {"id": a["id"]})
    assert "Carlinhos" in detail["aliases"] and detail["facts"][0]["text"] == "Carlinhos joga bola."
    core.call("actions.undo", {"operation_id": res["operation_id"]})
    assert len(core.call("memory.list", {"types": ["person"]})) == 2
    with pytest.raises(RpcError):
        core.call("memory.node.get", {"id": "naoexiste"})


def test_ferramenta_salvar_memoria_pelo_chat(core, fake):
    fake.tool_models = {"qwen3:4b"}
    core.call("ollama.refresh")
    fake.tool_calls_queue = [{"name": "salvar_memoria", "arguments": {
        "texto": "Marina prefere receber relatórios às sextas.", "tipo": "preferencia", "sobre": "Marina",
        "sobre_tipo": "pessoa"}}]
    _, msg = _chat(core, "Lembre que a Marina prefere receber relatórios às sextas")
    assert msg["meta"]["tools"][0]["status"] == "done"
    marina = _person(core, "Marina")
    facts = core.call("memory.node.get", {"id": marina["id"]})["facts"]
    assert facts[0]["text"] == "Marina prefere receber relatórios às sextas."


def test_memoria_persiste_apos_reiniciar(tmp_path, fake):
    d = tmp_path / "dados"
    c = _start(d, fake)
    try:
        _chat(c, "O Deivis Souza é dono da Clínica Sorriso.")
        _extracted(c)
    finally:
        c.stop()
    c = _start(d, fake)
    try:
        titles = {n["title"] for n in c.call("memory.list")}
        assert titles == {"Deivis Souza", "Clínica Sorriso"}
        assert c.call("memory.search", {"query": "telefone Deivis"})
    finally:
        c.stop()
