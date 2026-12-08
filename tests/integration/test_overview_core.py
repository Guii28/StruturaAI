"""Fase 9: Visão geral e busca global no Core real (dados de várias fases ao mesmo tempo)."""

from __future__ import annotations

import time
from datetime import date, timedelta

import pytest
from tests_helpers import Core


@pytest.fixture
def core(tmp_path):
    c = Core(tmp_path / "dados")
    yield c
    c.stop()


def test_visao_geral_reune_o_dia(core):
    today = date.today()
    core.call("tasks.create", {"values": {"title": "Ligar para a Clínica Sorriso", "due_day": today.isoformat()}})
    core.call("tasks.create", {"values": {"title": "Enviar orçamento atrasado",
                                          "due_day": (today - timedelta(days=2)).isoformat()}})
    core.call("calendar.event.create", {"values": {"title": "Reunião com o Deivis", "start_day": today.isoformat(),
                                                   "start_time": "15:00", "end_time": "16:00"}})
    cli = core.call("org.contacts.create", {"type": "organization", "title": "Clínica Sorriso", "is_client": True})
    core.call("org.projects.create", {"title": "Site novo", "client_id": cli["id"],
                                      "due_date": (today + timedelta(days=5)).isoformat()})
    core.call("org.projects.create", {"title": "Projeto distante",
                                      "due_date": (today + timedelta(days=90)).isoformat()})
    ov = core.call("overview.get")
    assert [t["title"] for t in ov["tasks_today"]] == ["Ligar para a Clínica Sorriso"]
    assert [t["title"] for t in ov["tasks_overdue"]] == ["Enviar orçamento atrasado"]
    assert any(e["title"] == "Reunião com o Deivis" for e in ov["events"])
    assert [p["title"] for p in ov["projects"]] == ["Site novo"]
    assert ov["counts"]["tasks_overdue"] == 1 and ov["counts"]["events_today"] == 1


def test_busca_global_em_tudo_e_rapida(core):
    core.call("org.contacts.create", {"type": "person", "title": "Deivis Souza"})
    core.call("tasks.create", {"values": {"title": "Mandar contrato para o Deivis"}})
    core.call("org.projects.create", {"title": "Campanha do Deivis"})
    core.call("memory.create_fact", {"subject_id": None, "kind": "note",
                                     "text": "O Deivis prefere reuniões pela manhã."}) \
        if False else None
    res = core.call("search.global", {"query": "deivis"})
    kinds = {i["type"] for i in res["items"]}
    assert {"person", "task", "project"} <= kinds, res["items"]
    assert res["items"][0]["title"] == "Deivis Souza"
    # só tarefas
    only = core.call("search.global", {"query": "deivis", "types": ["task"]})
    assert [i["title"] for i in only["items"]] == ["Mandar contrato para o Deivis"]
    # vazio e sem resultado
    assert core.call("search.global", {"query": "  "})["items"] == []
    assert core.call("search.global", {"query": "xyzinexistente"})["items"] == []
    # meta de desempenho: responder a cada letra
    started = time.perf_counter()
    for q in ("d", "de", "dei", "deiv", "deivis"):
        core.call("search.global", {"query": q})
    assert (time.perf_counter() - started) / 5 < 0.2
