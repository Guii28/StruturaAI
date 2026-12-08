"""Testes de interface: QML real + Core real + Ollama simulado."""

from __future__ import annotations

from datetime import date

import pytest
from fixtures.fake_ollama import FakeOllama
from PySide6.QtCore import Q_ARG, QtMsgType, qInstallMessageHandler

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
    # a última requisição pode ser a extração da memória: pega a da conversa
    sent = next(r["body"]["messages"] for r in reversed(runtime.fake.requests)
                if any(m.get("content") == "Continue" for m in r["body"].get("messages", [])))
    assert any(m["content"] == "Olá, StruturaAI" for m in sent), [(m["role"], m["content"][:60]) for m in sent]


def test_core_reinicia_sozinho_e_dados_continuam(runtime, qtbot):
    cid = runtime.chat.currentId
    runtime.link._proc.process.kill()  # simula uma queda do Core
    qtbot.waitUntil(lambda: runtime.link.state != "ready", timeout=10000)
    qtbot.waitUntil(lambda: runtime.link.state == "ready", timeout=30000)
    qtbot.waitUntil(lambda: runtime.chat.conversations.count == 1, timeout=10000)
    runtime.chat.open(cid)
    qtbot.waitUntil(lambda: runtime.chat.messages.count >= 4, timeout=10000)
    assert runtime.chat.messages.items[0]["content"] == "Olá, StruturaAI"


# ---------------------------------------------------------------------- Fase 2
def _settings_screen(rt):
    from PySide6.QtQuick import QQuickItem

    return next(o for o in rt.window().findChildren(QQuickItem) if o.property("pages") is not None)


def test_paginas_do_gerenciador_de_ia(runtime, qtbot):
    qtbot.waitUntil(lambda: len(runtime.ai.functions) == 8, timeout=10000)
    qtbot.waitUntil(lambda: len(runtime.permissions.items) > 10, timeout=10000)
    win = runtime.window()
    win.setProperty("section", 10)
    qtbot.wait(100)
    screen = _settings_screen(runtime)
    for page in range(13):
        screen.setProperty("page", page)
        qtbot.wait(120)
    runtime.ai.updateProfile("writing", {"model": "llama3.2:3b"})
    qtbot.waitUntil(lambda: next(f for f in runtime.ai.functions if f["function"] == "writing")
                    ["profile"]["model"] == "llama3.2:3b", timeout=5000)
    runtime.permissions.setMode("excluir_dados", "confirm")
    win.setProperty("section", 1)
    assert not qml_errors(runtime), qml_errors(runtime)


def test_funcao_escolhida_na_conversa(runtime, qtbot):
    runtime.chat.setModel("")
    runtime.chat.setFunction("writing")
    runtime.chat.newConversation()
    assert runtime.chat.send("Escreva um convite curto")
    msgs = runtime.chat.messages
    qtbot.waitUntil(lambda: msgs.count == 2 and msgs.items[1]["status"] == "complete", timeout=10000)
    assert msgs.items[1]["function_label"] == "Escrita"
    assert msgs.items[1]["model_name"] == "llama3.2:3b"
    assert msgs.items[1]["routed_by"] == "manual"
    runtime.chat.setFunction("")
    assert not qml_errors(runtime), qml_errors(runtime)


def test_confirmacao_de_acao_e_desfazer(runtime, qtbot):
    fake = runtime.fake
    fake.tool_models = {"qwen3:4b"}
    runtime.ollama.refresh()
    qtbot.waitUntil(lambda: any("tools" in (m.get("capabilities") or []) for m in runtime.ollama.models),
                    timeout=10000)
    target = runtime.chat.currentId          # conversa "Escreva um convite curto"
    total = runtime.chat.conversations.count
    runtime.chat.newConversation()
    fake.tool_calls_queue = [{"name": "excluir_conversa", "arguments": {"conversa_id": target}}]
    assert runtime.chat.send("Apague a conversa do convite")
    qtbot.waitUntil(lambda: len(runtime.actions.pending) == 1, timeout=10000)
    assert "Excluir a conversa" in runtime.actions.pending[0]["label"]
    qtbot.wait(150)  # cartão de confirmação desenhado
    runtime.actions.decide(runtime.actions.pending[0]["id"], True)
    msgs = runtime.chat.messages
    qtbot.waitUntil(lambda: msgs.count == 2 and msgs.items[1]["status"] == "complete", timeout=10000)
    assert msgs.items[1]["tools"][0]["status"] == "done"
    qtbot.waitUntil(lambda: runtime.chat.conversations.get(target) is None, timeout=5000)
    assert runtime.chat.conversations.count == total  # -1 excluída, +1 nova
    qtbot.waitUntil(lambda: runtime.actions.items and runtime.actions.items[0]["can_undo"], timeout=5000)
    runtime.actions.undo(runtime.actions.items[0]["id"])
    qtbot.waitUntil(lambda: runtime.chat.conversations.get(target) is not None, timeout=5000)
    fake.tool_models = set()
    assert not qml_errors(runtime), qml_errors(runtime)


def test_tela_de_memoria_grafo_detalhes_e_fontes(runtime, qtbot):
    fake = runtime.fake
    fake.models = ["llama3.2:3b", "qwen3:4b", "nomic-embed-text:latest"]
    fake.extractions = {"Clínica Sorriso": {
        "relevante": True,
        "entidades": [{"nome": "Deivis Souza", "tipo": "pessoa", "descricao": "Dono da Clínica Sorriso"},
                      {"nome": "Clínica Sorriso", "tipo": "empresa", "descricao": ""}],
        "fatos": [{"tipo": "preferencia", "sujeito": "Deivis Souza", "texto": "Deivis prefere reuniões pela manhã.",
                   "chave": "", "confianca": 0.9, "data": ""}],
        "relacoes": [{"origem": "Deivis Souza", "relacao": "trabalha_em", "destino": "Clínica Sorriso"}]}}
    runtime.ollama.refresh()
    mem = runtime.memory
    runtime.chat.newConversation()
    assert runtime.chat.send("O Deivis Souza é dono da Clínica Sorriso e prefere reuniões pela manhã")
    qtbot.waitUntil(lambda: len(mem.graphNodes) >= 2, timeout=15000)
    win = runtime.window()
    win.setProperty("section", 2)
    qtbot.wait(300)
    assert {n["label"] for n in mem.graphNodes} >= {"Deivis Souza", "Clínica Sorriso"}
    assert len(mem.graphEdges) >= 1 and "pessoa" in mem.summary
    deivis = next(n for n in mem.graphNodes if n["label"] == "Deivis Souza")
    mem.select(deivis["id"])
    qtbot.waitUntil(lambda: mem.detail.get("node", {}).get("id") == deivis["id"], timeout=5000)
    assert mem.detail["facts"][0]["text"] == "Deivis prefere reuniões pela manhã."
    assert mem.detail["provenance"]
    mem.focus(deivis["id"])
    qtbot.waitUntil(lambda: mem.center == deivis["id"], timeout=5000)
    # correção manual pela tela
    mem.updateFact(mem.detail["facts"][0]["id"], "Deivis prefere reuniões às 9h.")
    qtbot.waitUntil(lambda: bool(mem.detail.get("facts"))
                    and mem.detail["facts"][0]["text"] == "Deivis prefere reuniões às 9h.", timeout=5000)
    # busca
    mem.search("reuniões")
    qtbot.waitUntil(lambda: not mem.searching and bool(mem.results), timeout=15000)
    qtbot.wait(200)
    mem.search("")
    # a próxima resposta mostra a memória consultada
    win.setProperty("section", 1)
    assert runtime.chat.send("Que horas o Deivis prefere reunião?")
    msgs = runtime.chat.messages
    qtbot.waitUntil(lambda: msgs.count == 4 and msgs.items[3]["status"] == "complete", timeout=15000)
    assert any(s["label"] == "Deivis Souza" for s in msgs.items[3]["sources"])
    mem.openNode(deivis["id"])
    qtbot.waitUntil(lambda: win.property("section") == 2, timeout=3000)
    qtbot.wait(200)
    assert not qml_errors(runtime), qml_errors(runtime)


def test_setores_pessoas_e_projetos(runtime, qtbot):
    """Fase 4: telas de organização com Core real (setor, espaço, cadastro, projeto, kanban, calendário)."""
    from PySide6.QtQuick import QQuickItem

    org = runtime.org
    win = runtime.window()
    win.setProperty("section", 3)
    org.createSector("Clientes", "")
    qtbot.waitUntil(lambda: any(s["name"] == "Clientes" for s in org.sectors), timeout=5000)
    sector = next(s for s in org.sectors if s["name"] == "Clientes")
    org.createSpace({"title": "Clínica Sorriso", "sector_id": sector["id"], "kind": "client"})
    qtbot.waitUntil(lambda: org.spaceId != "" and org.space.get("space", {}).get("title") == "Clínica Sorriso",
                    timeout=5000)
    space_id = org.spaceId
    qtbot.wait(200)

    win.setProperty("section", 4)
    org.createContact("organization", "Padaria Pão Quente",
                      {"category": "Cliente", "is_client": True,
                       "contacts": [{"kind": "phone", "value": "(41) 99999-1234"}]})
    qtbot.waitUntil(lambda: org.contact.get("entity", {}).get("title") == "Padaria Pão Quente", timeout=5000)
    ent = org.contact["entity"]
    assert ent["is_client"] and ent["contacts"][0]["kind"] == "phone"
    org.addContactPoint(ent["id"], "email", "contato@paoquente.com.br", "")
    qtbot.waitUntil(lambda: len(org.contact.get("entity", {}).get("contacts", [])) == 2, timeout=5000)
    qtbot.wait(200)

    win.setProperty("section", 5)
    org.createProject({"title": "Site da padaria", "client_id": ent["id"], "space_id": space_id,
                       "due_date": date.today().isoformat(), "priority": "high"})
    qtbot.waitUntil(lambda: org.project.get("project", {}).get("title") == "Site da padaria", timeout=5000)
    pid = org.projectId
    qtbot.waitUntil(lambda: any(p["id"] == pid for p in org.projects), timeout=5000)
    screen = next(o for o in win.findChildren(QQuickItem) if o.objectName() == "projectsScreen")
    for view in ("kanban", "calendar", "list"):
        screen.setProperty("view", view)
        qtbot.wait(150)
    done = next(s for s in org.stages if s["id"] == "st_project_done")
    org.moveProject(pid, done["id"], 0)
    qtbot.waitUntil(lambda: org.project.get("project", {}).get("stage_id") == done["id"], timeout=5000)
    assert any(any(p["id"] == pid for p in d.get("items", [])) for d in org.calendarDays)

    # conversa dentro do espaço
    win.setProperty("section", 1)
    runtime.chat.newConversationIn(space_id, "Clínica Sorriso")
    assert runtime.chat.currentSpaceTitle == "Clínica Sorriso"
    assert runtime.chat.send("Anote: a Clínica Sorriso quer o orçamento até sexta")
    qtbot.waitUntil(lambda: runtime.chat.currentId != "" and runtime.chat.currentSpaceId == space_id, timeout=10000)
    qtbot.waitUntil(lambda: not runtime.chat.streaming, timeout=10000)
    assert not qml_errors(runtime), qml_errors(runtime)


def test_visao_geral_e_busca_global(runtime, qtbot):
    """Fase 9: a Visão geral mostra o dia e a busca global (Ctrl+K) abre o item na tela dele."""
    from PySide6.QtCore import QObject

    home, org = runtime.home, runtime.org
    win = runtime.window()
    values = {"title": "Ligar para a Padaria", "due_day": date.today().isoformat()}
    runtime.link.call("tasks.create", {"values": values}, lambda v, e: None)
    qtbot.waitUntil(lambda: any(t["title"] == "Ligar para a Padaria" for t in home.overview.get("tasks_today", [])),
                    timeout=8000)
    win.setProperty("section", 0)
    qtbot.wait(200)
    search = win.findChild(QObject, "globalSearch")
    search.open()
    qtbot.wait(100)
    home.search("padaria")
    qtbot.waitUntil(lambda: not home.searching and len(home.results) >= 2, timeout=5000)
    kinds = {r["type"] for r in home.results}
    assert {"organization", "task"} <= kinds, home.results
    target = next(r for r in home.results if r["type"] == "organization")
    win.metaObject().invokeMethod(win, "openItem", Q_ARG("QVariant", target))
    qtbot.waitUntil(lambda: win.property("section") == 4 and org.contactId == target["id"], timeout=3000)
    search.close()
    assert not qml_errors(runtime), qml_errors(runtime)
