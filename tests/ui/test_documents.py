"""Interface dos documentos: QML real + Core real + Ollama simulado."""

from __future__ import annotations

import pytest
from fixtures.fake_ollama import FakeOllama
from PySide6.QtCore import QMetaObject, QObject, QtMsgType, QUrl, qInstallMessageHandler
from PySide6.QtGui import QDesktopServices
from PySide6.QtQuick import QQuickItem

from struturaai.ui.app import build

QML_ERRORS = ("TypeError", "ReferenceError", "Unable to assign", "is not a type", "failed to load",
              "Cannot read property", "unavailable", "Binding loop", "is not installed")


@pytest.fixture(scope="module")
def runtime(tmp_path_factory, qapp):
    messages: list[str] = []
    qInstallMessageHandler(lambda t, c, m: messages.append(m) if t != QtMsgType.QtDebugMsg else None)
    fake = FakeOllama().start()
    rt = build(["teste"], data_dir=tmp_path_factory.mktemp("ui-docs") / "dados", single_instance=False)
    rt.messages = messages
    rt.fake = fake
    rt.toasts = []
    rt.app_ctrl.toast.connect(lambda kind, text: rt.toasts.append((kind, text)))
    yield rt
    rt.link.shutdown()
    rt.window().close()
    fake.stop()
    qInstallMessageHandler(None)


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    d = tmp_path_factory.mktemp("arquivos") / "Obra"
    d.mkdir()
    (d / "contrato.txt").write_text("Contrato de reforma. O prazo de entrega é de 45 dias.", encoding="utf-8")
    (d / "contrato_novo.txt").write_text("Contrato de reforma. O prazo de entrega é de 60 dias.", encoding="utf-8")
    (d / "notas.md").write_text("# Telhado\n\nTrocar as telhas quebradas <img src='x'>.", encoding="utf-8")
    return d


def qml_errors(rt) -> list[str]:
    return [m for m in rt.messages if any(e in m for e in QML_ERRORS)]


def _doc(rt, title):
    return next(d for d in rt.documents.allDocuments if d["title"] == title)


def _settings_screen(rt):
    return next(o for o in rt.window().findChildren(QQuickItem) if o.property("pages") is not None)


def test_estado_vazio(runtime, qtbot):
    qtbot.waitUntil(lambda: runtime.link.state == "ready", timeout=30000)
    runtime.app_ctrl.setSettings({"ollama.base_url": runtime.fake.url, "ollama.default_model": "qwen3:4b"})
    qtbot.waitUntil(lambda: runtime.ollama.state == "connected", timeout=10000)
    qtbot.waitUntil(lambda: bool(runtime.documents.stats), timeout=10000)
    runtime.window().setProperty("section", 9)
    qtbot.wait(200)
    assert runtime.documents.roots == [] and runtime.documents.documents.count == 0
    assert not qml_errors(runtime), qml_errors(runtime)


def test_autoriza_pasta_e_indexa(runtime, folder, qtbot):
    docs = runtime.documents
    docs.addRoot(QUrl.fromLocalFile(str(folder)).toString())   # como o seletor de pastas entrega
    qtbot.waitUntil(lambda: docs.documents.count == 3
                    and all(d["status"] == "indexed" for d in docs.documents.items), timeout=30000)
    qtbot.waitUntil(lambda: bool(docs.roots) and docs.roots[0]["total"] == 3 and docs.roots[0]["pending"] == 0,
                    timeout=10000)
    assert docs.roots[0]["name"] == "Obra" and "3 documentos em 1 pasta" in docs.summary
    assert docs.documents.items[0]["status_label"] == "Indexado"
    qtbot.wait(200)
    docs.setRootFilter(docs.roots[0]["id"])
    qtbot.wait(300)
    assert docs.documents.count == 3 and docs.rootFilter == docs.roots[0]["id"]
    docs.setRootFilter(docs.roots[0]["id"])      # clicar de novo tira o filtro
    assert docs.rootFilter == ""
    docs.addRoot(str(folder))                    # repetida: erro mostrado ao usuário
    qtbot.waitUntil(lambda: any(k == "error" and "já está autorizada" in t for k, t in runtime.toasts), timeout=5000)
    assert not qml_errors(runtime), qml_errors(runtime)


def test_busca_detalhe_abrir_e_comparar(runtime, qtbot, monkeypatch):
    docs = runtime.documents
    docs.search("telhas")
    qtbot.waitUntil(lambda: not docs.searching and bool(docs.results), timeout=15000)
    hit = next(r for r in docs.results if r["title"] == "notas.md")
    assert hit["citation"].startswith("notas.md") and "telhas" in hit["snippet"]
    qtbot.wait(200)
    docs.select(hit["document_id"])
    qtbot.waitUntil(lambda: docs.detail.get("title") == "notas.md", timeout=5000)
    assert docs.detail["chunks"] and docs.detail["path"].endswith("notas.md")
    qtbot.wait(200)
    docs.search("")
    assert docs.results == []

    opened: list[str] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toLocalFile()) or True)
    docs.openFile(docs.selectedId)
    qtbot.waitUntil(lambda: len(opened) == 1, timeout=5000)
    docs.openFolder(docs.selectedId)
    qtbot.waitUntil(lambda: len(opened) == 2, timeout=5000)
    assert opened[0].endswith("notas.md") and opened[1].endswith("Obra")

    a, b = _doc(runtime, "contrato.txt")["id"], _doc(runtime, "contrato_novo.txt")["id"]
    docs.select(a)
    qtbot.waitUntil(lambda: docs.detail.get("id") == a, timeout=5000)
    win = runtime.window()      # manter a referência viva enquanto o filho é usado
    win.setProperty("section", 9)
    dialog = win.findChild(QObject, "compareDialog")
    assert dialog is not None
    docs.compare(a, b)
    QMetaObject.invokeMethod(dialog, "open")
    qtbot.waitUntil(lambda: not docs.comparing and bool(docs.comparison), timeout=15000)
    assert docs.comparison["differences"] >= 1
    assert "60 dias" in docs.comparison["changed"][0]["b"]["text"]
    qtbot.wait(300)
    QMetaObject.invokeMethod(dialog, "close")
    qtbot.waitUntil(lambda: docs.comparison == {}, timeout=5000)
    assert not qml_errors(runtime), qml_errors(runtime)


def test_projeto_na_pasta_e_no_documento(runtime, qtbot):
    docs = runtime.documents
    runtime.memory.createEntity("project", "Reforma da casa", "")
    qtbot.waitUntil(lambda: len(docs.projects) == 1, timeout=10000)
    project, root = docs.projects[0]["id"], docs.roots[0]["id"]
    doc = _doc(runtime, "contrato.txt")["id"]
    docs.select(doc)
    docs.link(doc, project)
    qtbot.waitUntil(lambda: [x["id"] for x in docs.detail.get("links", [])] == [project], timeout=5000)
    qtbot.wait(150)
    docs.unlink(doc, project)
    qtbot.waitUntil(lambda: docs.detail.get("links") == [], timeout=5000)
    docs.setRootProject(root, project)
    qtbot.waitUntil(lambda: docs.roots[0]["project_id"] == project, timeout=5000)
    docs.setRootProject(root, "")
    qtbot.waitUntil(lambda: docs.roots[0]["project_id"] is None, timeout=5000)
    docs.reindex(doc)
    docs.rescan()
    docs.rescan(root)
    qtbot.wait(800)
    qtbot.waitUntil(lambda: docs.detail.get("status") == "indexed", timeout=15000)
    assert not qml_errors(runtime), qml_errors(runtime)


def test_fonte_de_documento_no_chat(runtime, qtbot):
    win = runtime.window()
    win.setProperty("section", 1)
    runtime.chat.newConversation()
    assert runtime.chat.send("O que diz o documento sobre o prazo de entrega do contrato?")
    msgs = runtime.chat.messages
    qtbot.waitUntil(lambda: msgs.count == 2 and msgs.items[1]["status"] == "complete", timeout=15000)
    source = next(s for s in msgs.items[1]["sources"] if s["type"] == "document")
    assert source["ref"].startswith("D") and source["label"].startswith("contrato")
    qtbot.wait(200)
    runtime.documents.openDocument(source["id"])
    assert win.property("section") == 9
    qtbot.waitUntil(lambda: runtime.documents.detail.get("id") == source["id"], timeout=5000)
    qtbot.wait(200)
    assert not qml_errors(runtime), qml_errors(runtime)


def test_pagina_de_configuracoes(runtime, qtbot):
    win = runtime.window()
    win.setProperty("section", 10)
    qtbot.wait(100)
    screen = _settings_screen(runtime)
    pages = screen.property("pages")
    pages = pages.toVariant() if hasattr(pages, "toVariant") else pages
    assert pages[-1]["title"] == "Documentos"
    screen.setProperty("page", len(pages) - 1)
    qtbot.wait(300)
    qtbot.waitUntil(lambda: bool(runtime.documents.research), timeout=5000)
    assert [p["code"] for p in runtime.documents.researchProviders] == ["duckduckgo"]
    switch = screen.findChild(QObject, "researchSwitch")
    assert switch is not None and switch.property("enabled") and not switch.property("checked")
    runtime.app_ctrl.setSetting("documents.rescan_minutes", 0)
    qtbot.waitUntil(lambda: runtime.app_ctrl.settings["documents.rescan_minutes"] == 0, timeout=5000)
    qtbot.wait(150)
    assert not qml_errors(runtime), qml_errors(runtime)


def test_remover_pasta(runtime, folder, qtbot):
    docs = runtime.documents
    runtime.window().setProperty("section", 9)
    docs.removeRoot(docs.roots[0]["id"])
    qtbot.waitUntil(lambda: docs.roots == [] and docs.documents.count == 0 and docs.selectedId == "", timeout=10000)
    assert (folder / "contrato.txt").exists()
    qtbot.wait(150)
    assert not qml_errors(runtime), qml_errors(runtime)
