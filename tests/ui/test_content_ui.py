"""Tela de Conteúdo: QML real + Core real."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QtMsgType, qInstallMessageHandler
from PySide6.QtQuick import QQuickItem

from struturaai.ui.app import build

QML_ERRORS = ("TypeError", "ReferenceError", "Unable to assign", "is not a type", "failed to load",
              "Cannot read property", "unavailable", "Binding loop")


@pytest.fixture(scope="module")
def runtime(tmp_path_factory, qapp):
    messages: list[str] = []
    qInstallMessageHandler(lambda t, c, m: messages.append(m) if t != QtMsgType.QtDebugMsg else None)
    rt = build(["teste"], data_dir=tmp_path_factory.mktemp("ui-conteudo") / "dados", single_instance=False)
    rt.messages = messages
    yield rt
    rt.link.shutdown()
    qInstallMessageHandler(None)


def errors(rt) -> list[str]:
    return [m for m in rt.messages if any(e in m for e in QML_ERRORS)]


def test_criar_aprovar_publicar_e_anexar(runtime, qtbot, tmp_path):
    content = runtime.content
    qtbot.waitUntil(lambda: runtime.link.state == "ready" and len(content.stages) == 10, timeout=30000)
    win = runtime.window()
    win.setProperty("section", 7)
    qtbot.wait(200)
    screen = next(o for o in win.findChildren(QQuickItem) if o.property("clientOptions") is not None)

    content.startNew()
    qtbot.wait(100)
    content.save({"title": "Reels de teste", "format": "Reels", "publish_at": "10/01/2020 18:00",
                  "script": "Cena 1"})
    qtbot.waitUntil(lambda: content.detail.get("title") == "Reels de teste" and len(content.items) == 1, timeout=10000)
    cid = content.selectedId
    assert content.detail["publish_at_text"] == "10/01/2020 18:00"
    assert [i["id"] for i in content.overdue] == [cid]

    video = tmp_path / "corte.mp4"
    video.write_bytes(b"x")
    content.addFile(video.as_uri())
    qtbot.waitUntil(lambda: len(content.detail.get("files", [])) == 1, timeout=10000)
    assert content.detail["files"][0]["exists"]

    awaiting = next(s["id"] for s in content.stages if s["code"] == "awaiting_approval")
    content.move(cid, awaiting)
    qtbot.waitUntil(lambda: len(content.awaiting) == 1, timeout=10000)
    for mode in ("calendar", "kanban", "list", "awaiting", "overdue", "published", "history"):
        screen.setProperty("mode", mode)
        qtbot.wait(120)
    content.approve(cid)
    qtbot.waitUntil(lambda: content.detail.get("stage_code") == "approved", timeout=10000)
    published = next(s["id"] for s in content.stages if s["code"] == "published")
    content.move(cid, published)
    qtbot.waitUntil(lambda: len(content.published) == 1 and len(content.history) == 1, timeout=10000)
    assert not content.overdue

    content.addStage("Captação")
    qtbot.waitUntil(lambda: len(content.stages) == 11 and len(content.columns) == 11, timeout=10000)
    content.deleteContent(cid)
    qtbot.waitUntil(lambda: not content.items and content.selectedId == "", timeout=10000)
    assert not errors(runtime), errors(runtime)
