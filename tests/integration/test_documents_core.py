"""Fase 7: documentos de ponta a ponta no Core real (processo separado) com Ollama simulado.

Autorização de pasta, indexação em segundo plano, busca com citação, mudanças no disco, retirada da
pasta, associação a projeto, comparação, uso no chat com fontes, ferramentas e persistência.
"""

from __future__ import annotations

import json
import re
import time

import pytest
from PIL import Image
from tests_helpers import Core
from unit.test_documents import make_pdf

from struturaai.core.documents import windows_ocr
from struturaai.shared.ipc.protocol import RpcError

OCR = windows_ocr.create()

EMBED = "nomic-embed-text:latest"
MULTA = "A multa por rescisao antecipada equivale a tres alugueis"


def _wait(pred, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        v = pred()
        if v:
            return v
        time.sleep(0.15)
    raise AssertionError("condição não atingida")


@pytest.fixture
def fake(fake_ollama):
    fake_ollama.models = ["qwen3:4b", EMBED]
    return fake_ollama


def _start(data_dir, fake):
    c = Core(data_dir)
    c.call("settings.set", {"values": {"ollama.base_url": fake.url, "ollama.default_model": "qwen3:4b",
                                       "ai.auto_routing": False}})
    _wait(lambda: (s := c.call("ollama.status"))["status"]["state"] == "connected" and s["models"])
    return c


@pytest.fixture
def core(tmp_path, fake):
    c = _start(tmp_path / "dados", fake)
    yield c
    c.stop()


@pytest.fixture
def folder(tmp_path):
    d = tmp_path / "arquivos"
    d.mkdir()
    make_pdf(d / "contrato_aluguel.pdf", ["Contrato de locacao do imovel comercial", MULTA])
    (d / "receita.txt").write_text("Bolo de cenoura com cobertura de chocolate.", encoding="utf-8")
    Image.new("RGB", (200, 80), "white").save(d / "foto.png")      # imagem sem nenhum texto
    (d / "quebrado.docx").write_bytes(b"lixo")
    return d


def _docs(core, **kw):
    return {d["title"]: d for d in core.call("documents.list", kw)}


def _indexed(core, total):
    def ready():
        s = core.call("documents.status")
        st = s["stats"]
        done = (st["documents"] == total and not st["by_status"].get("pending")
                and all(r["last_scan_at"] for r in s["roots"]))
        return s if done else None
    return _wait(ready)


def _add(core, folder, total=4, **kw):
    root = core.call("documents.roots.add", {"path": str(folder), **kw})
    _indexed(core, total)
    return root


def _chat(core, text, **kw):
    r = core.call("chat.send", {"text": text, **kw})
    return r, core.wait_event("chat.done", lambda d: d["stream_id"] == r["stream_id"], timeout=20)["message"]


def _streams(fake):
    return [x["body"] for x in fake.requests if x["path"] == "/api/chat" and x["body"].get("stream")]


def test_autorizar_indexar_e_buscar_com_pagina(core, folder, fake):
    root = _add(core, folder)
    assert root["operation_id"] and root["name"] == "arquivos"
    docs = _docs(core)
    assert {t: d["status"] for t, d in docs.items()} == {
        "contrato_aluguel.pdf": "indexed", "receita.txt": "indexed", "foto.png": "no_text" if OCR else "needs_ocr",
        "quebrado.docx": "error"}
    assert docs["contrato_aluguel.pdf"]["page_count"] == 2 and docs["quebrado.docx"]["error"]

    hit = core.call("documents.search", {"query": "multa por rescisao"})[0]
    assert hit["title"] == "contrato_aluguel.pdf" and hit["page_from"] == 2
    assert hit["citation"] == "contrato_aluguel.pdf, p. 2" and "tres alugueis" in hit["snippet"]
    # arquivo sem texto é achado pelo nome
    assert core.call("documents.search", {"query": "foto"})[0]["title"] == "foto.png"
    detail = core.call("documents.get", {"id": hit["document_id"]})
    assert [c["where"] for c in detail["chunks"]] == ["p. 1", "p. 2"]

    # vetores dos trechos em segundo plano, com o prefixo do nomic
    st = _wait(lambda: (s := core.call("documents.status")["stats"])["embedded"] >= s["chunks"] > 0 and s)
    assert st["embedding_model"] == EMBED and st["ocr"] == (OCR.label if OCR else None)
    inputs = [i for x in fake.requests if x["path"] == "/api/embed" for i in x["body"]["input"]]
    assert any(i.startswith("search_document: contrato_aluguel.pdf") for i in inputs)
    assert "significado" in core.call("documents.search", {"query": "multa rescisao antecipada alugueis"})[0]["why"]

    for bad in (str(folder), str(folder.parent), "C:\\", ""):
        with pytest.raises(RpcError):
            core.call("documents.roots.add", {"path": bad})
    with pytest.raises(RpcError):
        core.call("documents.get", {"id": "naoexiste"})


def test_mudar_renomear_apagar_e_reescanear(core, folder):
    _add(core, folder)
    project = core.call("memory.node.create", {"type": "project", "title": "Cozinha"})
    old = _docs(core)["receita.txt"]
    core.call("documents.link", {"id": old["id"], "node_id": project["id"]})

    (folder / "receita.txt").write_text("Pudim de leite condensado, receita da avó.", encoding="utf-8")
    core.call("documents.rescan")
    _wait(lambda: core.call("documents.search", {"query": "pudim condensado"}))
    assert not [h for h in core.call("documents.search", {"query": "cenoura"}) if "cenoura" in h["snippet"]]

    (folder / "receita.txt").rename(folder / "sobremesa.txt")
    core.call("documents.rescan")
    renamed = _wait(lambda: _docs(core).get("sobremesa.txt"))
    assert renamed["id"] == old["id"] and "receita.txt" not in _docs(core)
    assert [x["id"] for x in core.call("documents.get", {"id": old["id"]})["links"]] == [project["id"]]

    content = (folder / "sobremesa.txt").read_bytes()
    (folder / "sobremesa.txt").unlink()
    (folder / "novo.md").write_text("# Lista\ncomprar farinha", encoding="utf-8")
    core.call("documents.rescan")
    _wait(lambda: "sobremesa.txt" not in _docs(core) and "novo.md" in _docs(core))
    _indexed(core, 4)
    assert not [h for h in core.call("documents.search", {"query": "pudim"}) if h["document_id"] == old["id"]]
    with pytest.raises(RpcError):
        core.call("documents.get", {"id": old["id"]})

    # o arquivo volta: o mesmo documento (e a associação) reaparece
    (folder / "sobremesa.txt").write_bytes(content)
    core.call("documents.rescan")
    back = _wait(lambda: (d := _docs(core).get("sobremesa.txt")) and d["status"] == "indexed" and d)
    assert back["id"] == old["id"]
    assert core.call("documents.get", {"id": old["id"]})["links"]


def test_retirar_pasta_apaga_trechos_e_desfazer_restaura(core, folder):
    root = _add(core, folder)
    res = core.call("documents.roots.remove", {"id": root["id"]})
    s = core.call("documents.status")
    assert s["roots"] == [] and s["stats"]["documents"] == 0 and s["stats"]["chunks"] == 0
    assert core.call("documents.search", {"query": "multa rescisao"}) == []
    assert (folder / "contrato_aluguel.pdf").exists()          # o disco não é tocado

    core.call("actions.undo", {"operation_id": res["operation_id"]})
    _indexed(core, 4)
    assert core.call("documents.search", {"query": "multa rescisao"})[0]["page_from"] == 2

    # desfazer a autorização retira a pasta; com ela já retirada, o erro é explicado
    other = folder.parent / "outra"
    other.mkdir()
    added = core.call("documents.roots.add", {"path": str(other)})
    core.call("documents.roots.remove", {"id": added["id"]})
    with pytest.raises(RpcError, match="já foi retirada"):
        core.call("actions.undo", {"operation_id": added["operation_id"]})
    # desfazer uma retirada que agora se sobreporia a outra pasta é recusado
    res = core.call("documents.roots.remove", {"id": root["id"]})
    (folder / "sub").mkdir()
    core.call("documents.roots.add", {"path": str(folder / "sub")})
    with pytest.raises(RpcError, match="sobrepõe"):
        core.call("actions.undo", {"operation_id": res["operation_id"]})


def test_projeto_e_comparacao(core, folder):
    (folder / "v1.txt").write_text("O prazo é de dez dias. O valor é cem reais. Fim.", encoding="utf-8")
    (folder / "v2.txt").write_text("O prazo é de dez dias. O valor é duzentos reais. Fim.", encoding="utf-8")
    project = core.call("memory.node.create", {"type": "project", "title": "Sala Nova"})
    person = core.call("memory.node.create", {"type": "person", "title": "Marina"})
    root = _add(core, folder, total=6, project_id=project["id"])
    assert root["project_title"] == "Sala Nova"
    assert len(core.call("documents.list", {"project_id": project["id"]})) == 6
    assert core.call("documents.search", {"query": "multa", "project_id": project["id"]})
    assert [p["title"] for p in core.call("documents.status")["projects"]] == ["Sala Nova"]

    core.call("documents.roots.project", {"id": root["id"], "project_id": None})
    assert core.call("documents.list", {"project_id": project["id"]}) == []
    assert core.call("documents.search", {"query": "multa", "project_id": project["id"]}) == []
    core.call("documents.roots.project", {"id": root["id"], "project_id": project["id"]})
    assert len(core.call("documents.list", {"project_id": project["id"]})) == 6
    with pytest.raises(RpcError):
        core.call("documents.roots.project", {"id": root["id"], "project_id": person["id"]})

    docs = _docs(core)
    pdf = docs["contrato_aluguel.pdf"]["id"]
    linked = core.call("documents.link", {"id": pdf, "node_id": person["id"]})
    assert {x["title"] for x in linked["links"]} == {"Sala Nova", "Marina"}
    left = core.call("documents.unlink", {"id": pdf, "node_id": person["id"]})
    assert [x["title"] for x in left["links"]] == ["Sala Nova"]

    diff = core.call("documents.compare", {"a": docs["v1.txt"]["id"], "b": docs["v2.txt"]["id"]})
    assert diff["differences"] == 1 and 0 < diff["similarity"] < 1
    assert "cem" in diff["changed"][0]["a"]["text"] and "duzentos" in diff["changed"][0]["b"]["text"]
    for b in (docs["v1.txt"]["id"], docs["foto.png"]["id"]):
        with pytest.raises(RpcError):
            core.call("documents.compare", {"a": docs["v1.txt"]["id"], "b": b})


def test_chat_usa_documentos_com_fontes(core, folder, fake):
    core.call("memory.node.create", {"type": "project", "title": "Aluguel"})
    _add(core, folder)
    _, msg = _chat(core, "Qual é a multa por rescisao do contrato de aluguel?", function="documents")
    sources = msg["meta"]["sources"]
    docs = [s for s in sources if s["type"] == "document"]
    assert docs[0]["ref"] == "D1" and all(s["label"].startswith("contrato_aluguel.pdf, p. ") for s in docs[:1])
    assert any(s["label"] == "contrato_aluguel.pdf, p. 2" for s in docs)
    system = _streams(fake)[-1]["messages"][0]["content"]
    assert "[D1] contrato_aluguel.pdf" in system and MULTA in system
    # as fontes da memória seguem a mesma numeração [n] do bloco enviado ao modelo
    memory = [s for s in sources if "ref" not in s]
    assert [s["label"] for s in memory] == ["Aluguel"]
    assert re.findall(r"^\[(\d+)\]", system, re.M) == ["1"]
    assert sources[:len(memory)] == memory

    # conversa que não é sobre arquivos não consulta os documentos
    _, msg = _chat(core, "Bom dia, tudo bem com você?")
    assert not [s for s in msg["meta"].get("sources", []) if s["type"] == "document"]
    assert MULTA not in _streams(fake)[-1]["messages"][0]["content"]
    # desligado nas configurações
    core.call("settings.set", {"values": {"documents.use_in_chat": False}})
    _chat(core, "Qual é a multa do contrato?", function="documents")
    assert MULTA not in _streams(fake)[-1]["messages"][0]["content"]


def test_ferramentas_de_documentos_pelo_chat(core, folder, fake):
    fake.tool_models = {"qwen3:4b"}
    core.call("ollama.refresh")
    _add(core, folder)
    fake.tool_calls_queue = [{"name": "buscar_documentos", "arguments": {"consulta": "multa rescisao"}}]
    _, msg = _chat(core, "Quanto custa sair antes da hora?")
    assert msg["meta"]["tools"][0]["status"] == "done"
    assert msg["meta"]["sources"][0]["ref"] == "D1" and msg["meta"]["sources"][0]["type"] == "document"
    body = _streams(fake)[-1]
    result = json.loads(next(m for m in body["messages"] if m["role"] == "tool")["content"])
    assert result["resultados"][0]["referencia"] == "D1" and MULTA in result["resultados"][0]["texto"]
    offered = {t["function"]["name"] for t in body["tools"]}
    assert {"buscar_documentos", "ler_documento", "comparar_documentos", "associar_documento"} <= offered
    # a IA não autoriza pastas, e a pesquisa fica oculta enquanto desligada
    assert not offered & {"autorizar_pasta", "remover_pasta", "pesquisar_internet", "salvar_pesquisa"}

    fake.tool_calls_queue = [{"name": "ler_documento", "arguments": {"documento": "contrato_aluguel", "pagina": 2}}]
    _, msg = _chat(core, "Leia a segunda parte")
    result = json.loads([m for m in _streams(fake)[-1]["messages"] if m["role"] == "tool"][-1]["content"])
    assert result["referencia"] == "D1" and result["trechos"] == [{"onde": "p. 2", "texto": MULTA}]

    fake.tool_calls_queue = [{"name": "autorizar_pasta", "arguments": {"caminho": str(folder.parent)}}]
    _, msg = _chat(core, "Autorize a pasta de cima")
    assert msg["meta"]["tools"][0]["status"] == "invalid" and len(core.call("documents.status")["roots"]) == 1

    core.call("permissions.set", {"category": "pesquisar_documentos", "mode": "block"})
    fake.tool_calls_queue = [{"name": "buscar_documentos", "arguments": {"consulta": "multa"}}]
    _, msg = _chat(core, "Procure no contrato", function="documents")
    assert msg["meta"]["tools"][0]["status"] == "blocked" and not msg["meta"].get("sources")
    assert not any(MULTA in m["content"] for m in _streams(fake)[-1]["messages"])


def test_configuracoes_da_pesquisa(core):
    ddg = [{"code": "duckduckgo", "label": "DuckDuckGo (grátis, sem chave)", "configured": True}]
    assert core.call("research.status") == {"enabled": False, "available": False, "providers": ddg}
    values = core.call("settings.get")
    assert values["research.enabled"] is False and values["research.provider"] == "duckduckgo"
    core.call("settings.set", {"values": {"research.enabled": True, "research.provider": "inexistente",
                                          "research.max_results": 3}})
    assert core.call("research.status") == {"enabled": True, "available": False, "providers": ddg}
    for bad in ({"research.max_results": 0}, {"research.max_results": 50}):
        with pytest.raises(RpcError):
            core.call("settings.set", {"values": bad})


def test_documentos_persistem_apos_reiniciar(tmp_path, folder, fake):
    data = tmp_path / "dados"
    c = _start(data, fake)
    try:
        _add(c, folder)
        before = {t: d["id"] for t, d in _docs(c).items()}
        c.call("settings.set", {"values": {"research.max_results": 7}})
    finally:
        c.stop()
    (folder / "criado_com_o_app_fechado.txt").write_text("inventario do estoque", encoding="utf-8")
    c = _start(data, fake)
    try:
        _wait(lambda: c.call("documents.search", {"query": "inventario estoque"}))
        docs = _docs(c)
        assert {t: docs[t]["id"] for t in before} == before
        assert c.call("documents.search", {"query": "multa rescisao"})[0]["page_from"] == 2
        assert c.call("settings.get")["research.max_results"] == 7
        assert len(c.call("documents.status")["roots"]) == 1
    finally:
        c.stop()
