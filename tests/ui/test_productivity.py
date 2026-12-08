"""Telas de Tarefas e Calendário: QML real + Core real."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from PySide6.QtCore import QtMsgType, qInstallMessageHandler
from PySide6.QtQuick import QQuickItem
from ui.test_interface import qml_errors

from struturaai.ui.app import build
from struturaai.ui.calendar_controller import layout_day
from struturaai.ui.tasks_controller import br_to_date, br_to_time


@pytest.fixture(scope="module")
def runtime(tmp_path_factory, qapp):
    messages: list[str] = []
    qInstallMessageHandler(lambda t, c, m: messages.append(m) if t != QtMsgType.QtDebugMsg else None)
    rt = build(["teste"], data_dir=tmp_path_factory.mktemp("prod") / "dados", single_instance=False)
    rt.messages = messages
    yield rt
    rt.link.shutdown()
    qInstallMessageHandler(None)


def titles(rt) -> list[str]:
    return [t["title"] for g in rt.tasks.groups for t in g["items"]]


def test_campos_de_data_e_hora():
    assert br_to_date("15/03/2027") == "2027-03-15"
    assert br_to_date("") == ""
    assert br_to_date("31/02/2027") is None
    assert br_to_time("14h30") == "14:30"
    assert br_to_time("9h") == "09:00"
    assert br_to_time("25:00") is None


def test_sobrepostos_ficam_lado_a_lado():
    blocks = layout_day([{"from_min": 600, "to_min": 660}, {"from_min": 630, "to_min": 690},
                         {"from_min": 700, "to_min": 760}])
    assert [(b["lane"], b["lanes"]) for b in blocks] == [(0, 2), (1, 2), (0, 1)]


def test_tarefa_criada_em_linguagem_natural(runtime, qtbot):
    qtbot.waitUntil(lambda: runtime.link.state == "ready", timeout=30000)
    win = runtime.window()
    win.setProperty("section", 6)
    runtime.tasks.previewInput("Ligar para o fornecedor amanhã às 14h")
    qtbot.waitUntil(lambda: "14:00" in runtime.tasks.preview, timeout=5000)
    runtime.tasks.setView("tomorrow")
    assert runtime.tasks.quickAdd("Ligar para o fornecedor amanhã às 14h")
    qtbot.waitUntil(lambda: titles(runtime) == ["Ligar para o fornecedor"], timeout=5000)
    task_id = runtime.tasks.groups[0]["items"][0]["id"]
    runtime.tasks.select(task_id)
    qtbot.waitUntil(lambda: runtime.tasks.detail.get("id") == task_id, timeout=5000)
    runtime.tasks.addSubtask(task_id, "separar o orçamento")
    qtbot.waitUntil(lambda: len(runtime.tasks.detail.get("subtask_items", [])) == 1, timeout=5000)
    runtime.tasks.setDue(task_id, "15/03/2030", "10h")
    qtbot.waitUntil(lambda: runtime.tasks.detail.get("due_br") == "15/03/2030", timeout=5000)
    runtime.tasks.setDone(task_id, True)
    runtime.tasks.setView("done")
    qtbot.waitUntil(lambda: "Ligar para o fornecedor" in titles(runtime), timeout=5000)
    qtbot.wait(150)
    assert not qml_errors(runtime), qml_errors(runtime)


def test_calendario_em_todas_as_visoes(runtime, qtbot):
    win = runtime.window()
    win.setProperty("section", 8)
    loaded: list[dict] = []
    runtime.calendar.eventLoaded.connect(lambda data: loaded.append(data))
    tomorrow = date.today() + timedelta(days=1)
    runtime.calendar.newEvent(tomorrow.isoformat(), "10:00")
    qtbot.wait(150)
    form = {**loaded[-1], "title": "Reunião de obra", "rrule": "FREQ=WEEKLY"}
    assert runtime.calendar.saveEvent(form, False)
    runtime.calendar.openDay(tomorrow.isoformat())
    for view in ("day", "week", "month", "agenda"):
        runtime.calendar.setView(view)
        qtbot.waitUntil(lambda: any(i["title"] == "Reunião de obra"
                                    for d in runtime.calendar.days for i in d["items"]), timeout=5000)
        qtbot.wait(150)
    item = next(i for d in runtime.calendar.days for i in d["items"] if i["title"] == "Reunião de obra")
    count = len(loaded)
    runtime.calendar.editEvent(item["id"], item["occurrence"])
    qtbot.waitUntil(lambda: len(loaded) > count, timeout=5000)
    assert loaded[-1]["recurring"] and loaded[-1]["start_time"] == "10:00"
    qtbot.wait(150)
    assert not qml_errors(runtime), qml_errors(runtime)


def test_lembrete_aparece_e_pede_notificacao(runtime, qtbot):
    asked: list[tuple[str, str]] = []
    runtime.calendar.notificationRequested.connect(lambda t, b: asked.append((t, b)))
    runtime.link.event.emit("calendar.reminder", {"id": "r1", "title": "Consulta", "body": "Compromisso · Hoje",
                                                  "windows": True})
    assert runtime.calendar.reminders[0]["title"] == "Consulta"
    assert asked == [("Consulta", "Compromisso · Hoje")]
    qtbot.wait(150)
    runtime.calendar.dismissReminder("r1")
    assert runtime.calendar.reminders == []
    runtime.window().setProperty("section", 10)
    screen = next(o for o in runtime.window().findChildren(QQuickItem) if o.property("pages") is not None)
    screen.setProperty("page", 11)
    qtbot.wait(200)
    assert not qml_errors(runtime), qml_errors(runtime)


def test_editar_serie_de_varios_dias_nao_encurta(runtime, qtbot):
    win = runtime.window()
    win.setProperty("section", 8)
    loaded: list[dict] = []
    runtime.calendar.eventLoaded.connect(lambda data: loaded.append(data))
    start = date.today() + timedelta(days=2)
    runtime.calendar.newEvent(start.isoformat(), "20:00")
    form = {**loaded[-1], "title": "Plantão longo", "rrule": "FREQ=MONTHLY",
            "end_br": f"{start + timedelta(days=2):%d/%m/%Y}", "end_time": "18:00"}
    assert runtime.calendar.saveEvent(form, False)
    runtime.calendar.openDay(start.isoformat())
    runtime.calendar.setView("day")

    def found():
        return [i for d in runtime.calendar.days for i in d["items"] if i["title"] == "Plantão longo"]

    qtbot.waitUntil(lambda: bool(found()), timeout=5000)
    item = found()[0]
    count = len(loaded)
    runtime.calendar.editEvent(item["id"], item["occurrence"])
    qtbot.waitUntil(lambda: len(loaded) > count, timeout=5000)
    edit = {**loaded[-1], "series_start_day": loaded[-1]["start_day"]}
    assert runtime.calendar.saveEvent(edit, False)
    qtbot.wait(300)
    count = len(loaded)
    runtime.calendar.editEvent(item["id"], item["occurrence"])
    qtbot.waitUntil(lambda: len(loaded) > count, timeout=5000)
    assert loaded[-1]["end_br"] == form["end_br"] and loaded[-1]["end_time"] == "18:00"
