"""RPC de tarefas e calendário com o Core real."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from tests_helpers import Core

from struturaai.shared.ipc.protocol import RpcError


@pytest.fixture
def core(data_dir):
    c = Core(data_dir)
    yield c
    c.stop()


def test_tarefas_e_agenda_pelo_rpc(core):
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    task = core.call("tasks.create", {"values": {"title": "Enviar contrato amanhã às 9h"}, "natural": True})
    assert (task["title"], task["due_day"], task["due_time"], task["reminder_minutes"]) == (
        "Enviar contrato", tomorrow, "09:00", 0)
    core.wait_event("tasks.changed")
    event = core.call("calendar.event.create", {"values": {"title": "Vistoria", "start_day": tomorrow,
                                                           "start_time": "10:00", "end_time": "11:30"}})
    agenda = core.call("calendar.agenda", {"first": tomorrow, "last": tomorrow})
    assert [e["title"] for e in agenda["events"]] == ["Vistoria"]
    assert [t["title"] for t in agenda["tasks"]] == ["Enviar contrato"]
    assert core.call("tasks.list", {"view": "tomorrow"})["counts"]["tomorrow"] == 1

    core.call("tasks.delete", {"id": task["id"]})
    core.call("calendar.event.delete", {"id": event["id"]})
    assert core.call("calendar.agenda", {"first": tomorrow, "last": tomorrow}) == {"events": [], "tasks": []}
    deleted = [a for a in core.call("actions.list") if a["tool"] == "excluir_tarefa"][0]
    core.call("actions.undo", {"operation_id": deleted["id"]})
    assert core.call("tasks.get", {"id": task["id"]})["task"]["title"] == "Enviar contrato"

    status = core.call("calendar.google.status")
    assert status["has_client_id"] is False
    with pytest.raises(RpcError):
        core.call("calendar.google.connect")
    with pytest.raises(RpcError):
        core.call("calendar.event.create", {"values": {"title": "", "start_day": tomorrow}})
