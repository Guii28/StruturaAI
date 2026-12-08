"""Fase 4: organização de ponta a ponta no Core real com Ollama simulado.

Separação de contexto entre clientes no chat, busca transversal explícita, cadastros e projetos pelas
ferramentas da IA (com desfazer), sugestão de espaço a partir da conversa e persistência.
"""

from __future__ import annotations

import json
import time

import pytest
from tests_helpers import Core

from struturaai.shared.ipc.protocol import RpcError

ENTREGA_A = {
    "relevante": True, "entidades": [{"nome": "Deivis", "tipo": "pessoa", "descricao": ""}],
    "fatos": [{"tipo": "pendencia", "sujeito": "", "texto": "Entrega pendente: vídeo institucional até sexta.",
               "chave": "", "confianca": 0.9, "data": ""}], "relacoes": []}
ENTREGA_B = {
    "relevante": True, "entidades": [{"nome": "Marta", "tipo": "pessoa", "descricao": ""}],
    "fatos": [{"tipo": "pendencia", "sujeito": "", "texto": "Entrega pendente: catálogo de clareamento dental.",
               "chave": "", "confianca": 0.9, "data": ""}], "relacoes": []}
PROJETO_NOVO = {
    "relevante": True, "entidades": [{"nome": "Campanha de Verão", "tipo": "projeto", "descricao": ""},
                                     {"nome": "Padaria Trigo", "tipo": "empresa", "descricao": "Cliente novo"}],
    "fatos": [], "relacoes": [{"origem": "Padaria Trigo", "relacao": "cliente_de", "destino": "eu"}]}


def _wait(pred, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        v = pred()
        if v:
            return v
        time.sleep(0.2)
    raise AssertionError("condição não atingida")


@pytest.fixture
def fake(fake_ollama):
    fake_ollama.models = ["qwen3:4b"]
    fake_ollama.extractions = {"vídeo institucional": ENTREGA_A, "catálogo": ENTREGA_B,
                               "Campanha de Verão": PROJETO_NOVO}
    return fake_ollama


def _start(data_dir, fake):
    c = Core(data_dir)
    c.call("settings.set", {"values": {"ollama.base_url": fake.url, "ollama.default_model": "qwen3:4b",
                                       "ai.auto_routing": False}})
    _wait(lambda: c.call("ollama.status")["status"]["state"] == "connected")
    return c


@pytest.fixture
def core(tmp_path, fake):
    c = _start(tmp_path / "dados", fake)
    yield c
    c.stop()


def _chat(core, text, **kw):
    r = core.call("chat.send", {"text": text, **kw})
    return r, core.wait_event("chat.done", lambda d: d["stream_id"] == r["stream_id"], timeout=15)["message"]


def _extracted(core):
    return core.wait_event("memory.changed", lambda d: d["reason"] == "extracted", timeout=15)


def _tool_result(fake):
    for req in reversed(fake.requests):
        msgs = req["body"].get("messages", []) if req["path"] == "/api/chat" else []
        tools = [m for m in msgs if m.get("role") == "tool"]
        if tools:
            return json.loads(tools[-1]["content"])
    raise AssertionError("nenhum resultado de ferramenta")


def _system(fake):
    last = [x for x in fake.requests if x["path"] == "/api/chat" and x["body"].get("stream")][-1]
    return last["body"]["messages"][0]["content"]


def test_separacao_de_contexto_entre_clientes_no_chat(core, fake):
    setor = core.call("org.sectors.create", {"name": "Empresas que atendo"})
    a = core.call("org.spaces.create", {"title": "California Garden", "kind": "client", "sector_id": setor["id"]})
    b = core.call("org.spaces.create", {"title": "Clínica Sorriso", "kind": "client", "sector_id": setor["id"]})
    with pytest.raises(RpcError):
        core.call("org.spaces.create", {"title": "california garden"})
    ra, _ = _chat(core, "Anota: falta entregar o vídeo institucional até sexta, quem cuida é o Deivis.",
                  space_id=a["id"])
    _extracted(core)
    rb, _ = _chat(core, "Anota: falta entregar o catálogo de clareamento, com a Marta.", space_id=b["id"])
    _extracted(core)
    # cada conversa ficou no seu espaço, e o que foi aprendido também
    assert core.call("conversations.list", {"space_id": a["id"]})[0]["id"] == ra["conversation_id"]
    detail_a = core.call("org.spaces.get", {"id": a["id"]})
    assert [m["text"] for m in detail_a["memories"]] == ["Entrega pendente: vídeo institucional até sexta."]
    assert [m["title"] for m in detail_a["members"]] == ["Deivis"]
    # no espaço A, só as entregas de A vão para o contexto
    _, msg = _chat(core, "Quais são as entregas pendentes?", conversation_id=ra["conversation_id"])
    system = _system(fake)
    assert "vídeo institucional" in system and "catálogo" not in system
    assert "California Garden" in system
    assert {s["label"] for s in msg["meta"]["sources"]} and all("catálogo" not in s["text"]
                                                               for s in msg["meta"]["sources"])
    # pedido explícito: busca transversal em todos os espaços
    _chat(core, "Quais são as entregas pendentes em todos os meus espaços?", conversation_id=ra["conversation_id"])
    system = _system(fake)
    assert "vídeo institucional" in system and "catálogo" in system
    # conversa geral (fora de espaço) enxerga tudo
    _chat(core, "Quais são as entregas pendentes?")
    assert "catálogo" in _system(fake) and "vídeo" in _system(fake)
    # mover uma conversa para outro espaço
    moved = core.call("conversations.set_space", {"id": rb["conversation_id"], "space_id": None})
    assert moved["space_id"] is None


def test_ferramentas_cadastro_e_projeto_com_desfazer(core, fake):
    fake.tool_models = {"qwen3:4b"}
    core.call("ollama.refresh")
    fake.tool_calls_queue = [{"name": "criar_cadastro", "arguments": {
        "nome": "Deivis Souza", "tipo": "pessoa", "telefone": "(41) 99876-5432"}}]
    _, msg = _chat(core, "Cadastra o Deivis Souza, telefone (41) 99876-5432")
    assert msg["meta"]["tools"][0]["status"] == "done"
    fake.tool_calls_queue = [{"name": "atualizar_cadastro", "arguments": {"nome": "Deivis",
                                                                          "telefone": "41 91111-2222"}}]
    _, msg = _chat(core, "Adicione o novo telefone do Deivis: 41 91111-2222")
    assert msg["meta"]["tools"][0]["status"] == "done"
    deivis = core.call("org.contacts.list", {"query": "Deivis"})[0]
    assert deivis["phone"] == "41 91111-2222"
    assert len(core.call("org.contacts.get", {"id": deivis["id"]})["entity"]["contacts"]) == 2
    fake.tool_calls_queue = [{"name": "criar_projeto", "arguments": {
        "nome": "Site da Clínica", "cliente": "Clínica Sorriso", "responsaveis": ["Deivis"],
        "prazo": "2026-12-20", "prioridade": "alta"}}]
    _, msg = _chat(core, "Cria o projeto Site da Clínica para a Clínica Sorriso, prazo 20/12, o Deivis é responsável")
    assert msg["meta"]["tools"][0]["status"] == "done"
    proj = core.call("org.projects.list")[0]
    assert (proj["title"], proj["client_title"], proj["due_date"], proj["priority"]) == \
        ("Site da Clínica", "Clínica Sorriso", "2026-12-20", "high")
    assert [r["title"] for r in proj["responsibles"]] == ["Deivis Souza"]
    fake.tool_calls_queue = [{"name": "atualizar_projeto", "arguments": {"projeto": "Site da Clínica",
                                                                         "status": "em andamento"}}]
    _chat(core, "O site da clínica já está em andamento")
    assert core.call("org.projects.list")[0]["stage_label"] == "Em andamento"
    # a ficha para "o que preciso resolver com o Deivis?" inclui contatos e projetos
    fake.tool_calls_queue = [{"name": "obter_cadastro", "arguments": {"nome": "Deivis"}}]
    _chat(core, "O que preciso resolver com o Deivis?")
    res = _tool_result(fake)
    assert "Site da Clínica" in str(res["projetos"]) and any("91111" in c for c in res["contatos"])
    # desfazer pela auditoria: status volta e o projeto some
    acts = core.call("actions.list")
    upd = next(a for a in acts if a["tool"] == "atualizar_projeto")
    core.call("actions.undo", {"operation_id": upd["id"]})
    assert core.call("org.projects.list")[0]["stage_label"] == "Planejamento"
    crt = next(a for a in acts if a["tool"] == "criar_projeto")
    core.call("actions.undo", {"operation_id": crt["id"]})
    assert core.call("org.projects.list") == []
    tel = next(a for a in acts if a["tool"] == "atualizar_cadastro")
    core.call("actions.undo", {"operation_id": tel["id"]})
    assert core.call("org.contacts.list", {"query": "Deivis"})[0]["phone"] == "(41) 99876-5432"


def test_espaco_pela_ia_sem_duplicar(core, fake):
    fake.tool_models = {"qwen3:4b"}
    core.call("ollama.refresh")
    core.call("org.spaces.create", {"title": "California Garden", "kind": "client"})
    fake.tool_calls_queue = [{"name": "criar_espaco", "arguments": {"nome": "California Garden Imóveis",
                                                                    "tipo": "cliente", "setor": "Clientes"}}]
    _chat(core, "Cria um espaço para a California Garden Imóveis")
    res = _tool_result(fake)
    assert res["criado"] is False and "pergunta" in res
    assert len(core.call("org.spaces.list")) == 1 and core.call("org.sectors.list") == []
    fake.tool_calls_queue = [{"name": "criar_espaco", "arguments": {"nome": "Estudos de inglês", "tipo": "estudos",
                                                                    "setor": "Estudos"}}]
    _chat(core, "Cria um espaço de estudos de inglês")
    assert _tool_result(fake)["criado"] is True
    assert [s["name"] for s in core.call("org.sectors.list")] == ["Estudos"]


def test_sugestao_de_espaco_e_persistencia(tmp_path, fake):
    d = tmp_path / "dados"
    c = _start(d, fake)
    try:
        _chat(c, "Fechei a Campanha de Verão com a Padaria Trigo, cliente novo.")
        _extracted(c)
        sugs = _wait(lambda: c.call("org.suggestions.list"))
        assert {s["title"] for s in sugs} == {"Campanha de Verão", "Padaria Trigo"}
        padaria = next(s for s in sugs if s["title"] == "Padaria Trigo")
        sp = c.call("org.suggestions.accept", {"id": padaria["id"]})
        assert sp["kind"] == "client" and sp["entity_title"] == "Padaria Trigo"
        c.call("org.suggestions.dismiss", {"id": next(s for s in sugs if s["title"] != "Padaria Trigo")["id"]})
        assert c.call("org.suggestions.list") == []
        f = c.call("org.fields.create", {"applies_to": "organization", "label": "CNPJ"})
        org_id = sp["entity_id"]
        c.call("org.fields.set", {"node_id": org_id, "field_id": f["id"], "value": "12.345.678/0001-90"})
    finally:
        c.stop()
    c = _start(d, fake)
    try:
        assert [s["title"] for s in c.call("org.spaces.list")] == ["Padaria Trigo"]
        ent = c.call("org.contacts.get", {"id": org_id})["entity"]
        assert ent["fields"][0]["value"] == "12.345.678/0001-90"
        assert c.call("org.suggestions.list") == []
    finally:
        c.stop()
