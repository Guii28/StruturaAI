"""Tarefas, agenda, lembretes, ferramentas da IA e isolamento por espaço."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, time, timedelta

import pytest

from struturaai.core.ai.permissions import PermissionService
from struturaai.core.ai.tools import calendar_tools, task_tools
from struturaai.core.ai.tools.base import ToolContext, ToolExecutor, ToolRegistry
from struturaai.core.db.connection import open_database
from struturaai.core.db.migrate import migrate
from struturaai.core.events import EventBus
from struturaai.core.memory.search import Scope
from struturaai.core.memory.store import MemoryStore
from struturaai.core.repositories.operations import OperationRepository
from struturaai.core.repositories.settings import SettingsRepository
from struturaai.core.tasks.service import ProductivityService


class FakeCredentials(dict):
    def set(self, name, value):
        self[name] = value

    def delete(self, name):
        self.pop(name, None)


class FakeMemory:
    """Só o que a produtividade usa do MemoryService."""

    def __init__(self, conn):
        self.store = MemoryStore(conn)
        self.scope = None
        self.jobs = type("J", (), {"wake": lambda self: None})()

    def changed(self, reason):
        pass

    def scope_for(self, conversation_id, text):
        return self.scope


@pytest.fixture
def app(tmp_path):
    conn = open_database(tmp_path / "t.db")
    migrate(conn, None)
    bus = EventBus()
    service = ProductivityService(conn, bus, SettingsRepository(conn), FakeMemory(conn),
                                  credentials=FakeCredentials())
    registry = ToolRegistry()
    task_tools.register(registry, service)
    calendar_tools.register(registry, service)
    service.executor = ToolExecutor(registry, PermissionService(conn), OperationRepository(conn), bus)
    yield service
    conn.close()


def run(app, tool, args):
    record = asyncio.run(app.executor.execute(tool, args, ToolContext()))
    return record


def test_visoes_agrupamento_e_subtarefas(app):
    mem, tasks = app.memory.store, app.tasks
    person = mem.create_entity("person", "Deivis Souza")
    company = mem.create_entity("organization", "Clínica Sorriso")
    project = mem.create_entity("project", "Site novo")
    app.conn.execute("UPDATE project SET client_org_id=? WHERE node_id=?", (company["id"], project["id"]))
    today = date.today()
    main = tasks.create("Publicar o site", due_day=today, project_id=project["id"], priority="urgent",
                        people=[person["id"]])
    tasks.create("Revisar textos", parent_id=main["id"])
    tasks.create("Cobrar fornecedor", due_day=today - timedelta(days=2))
    tasks.create("Planejar o mês", due_day=today + timedelta(days=1))

    assert [t["title"] for t in tasks.list("today")] == ["Publicar o site"]
    assert [t["title"] for t in tasks.list("tomorrow")] == ["Planejar o mês"]
    assert [t["title"] for t in tasks.list("overdue")] == ["Cobrar fornecedor"]
    assert len(tasks.list("week")) == 2
    assert [t["title"] for t in tasks.list("open", client_id=company["id"])] == ["Publicar o site",
                                                                                "Revisar textos"]
    groups = tasks.group(tasks.list("open"), "priority")
    assert groups[0]["title"] == "Urgente"
    got = tasks.get(main["id"])
    assert got["subtasks"] == 1 and got["client_title"] == "Clínica Sorriso"
    assert got["people"][0]["title"] == "Deivis Souza"
    with pytest.raises(ValueError):
        tasks.update(main["id"], {"parent_id": tasks.subtasks(main["id"])[0]["id"]})

    payload = tasks.delete(main["id"])
    assert len(tasks.list("open")) == 2
    tasks.restore(payload)
    assert len(tasks.list("open")) == 4


def test_tarefa_repetitiva_gera_a_proxima(app):
    task = app.tasks.create("Tomar vitamina", due_day=date.today(), rrule="FREQ=DAILY")
    app.tasks.update(task["id"], {"status": "done"})
    [following] = app.tasks.list("open")
    assert following["due_day"] == (date.today() + timedelta(days=1)).isoformat()
    assert following["rrule"] == "FREQ=DAILY" and app.tasks.get(task["id"])["rrule"] == ""


def test_isolamento_por_espaco(app):
    space = app.memory.store.create_entity("space", "Califórnia Garden")
    app.tasks.create("Dentro", space_id=space["id"])
    app.tasks.create("Fora")
    app.events.create("Visita", date.today(), time(10), space_id=space["id"])
    app.events.create("Pessoal", date.today(), time(11))
    scope = Scope(space["id"], {space["id"]}, "Califórnia Garden")
    assert [t["title"] for t in app.tasks.list("open", scope=scope)] == ["Dentro"]
    assert [o["title"] for o in app.events.occurrences(date.today(), date.today(), scope=scope)] == ["Visita"]


def test_repeticao_uma_data_e_serie(app):
    start = date.today() + timedelta(days=1)
    event = app.events.create("Aula", start, time(19), rrule="FREQ=WEEKLY")
    window = (start, start + timedelta(days=27))
    occ = app.events.occurrences(*window)
    assert len(occ) == 4 and {o["end_time"] for o in occ} == {"20:00"}
    app.events.update(event["id"], {"start_time": time(18)}, occurrence=occ[1]["occurrence"])
    after = app.events.occurrences(*window)
    assert [o["start_time"] for o in after] == ["19:00", "18:00", "19:00", "19:00"]
    assert after[1]["end_time"] == "19:00" and not after[1]["recurring"]
    removed = app.events.delete(event["id"], occurrence=occ[2]["occurrence"])
    assert len(app.events.occurrences(*window)) == 3
    app.events.restore(removed)
    assert len(app.events.occurrences(*window)) == 4


def test_dia_inteiro_e_virada_da_noite(app):
    day = date.today()
    app.events.create("Feira", day, end_day=day + timedelta(days=2))
    app.events.create("Plantão", day, time(23), end_time=time(1))
    shown = app.events.occurrences(day + timedelta(days=1), day + timedelta(days=1))
    assert [o["title"] for o in shown] == ["Feira", "Plantão"]
    assert shown[0]["start_day"] == day.isoformat()
    with pytest.raises(ValueError):
        app.events.create("Errado", day, time(10), day - timedelta(days=1), time(11))


def test_lembretes_disparam_uma_vez_e_adiam(app):
    now = datetime.now(UTC)
    soon = (now + timedelta(minutes=30)).astimezone()
    app.events.create("Consulta", soon.date(), soon.time().replace(second=0, microsecond=0), reminder_minutes=15)
    assert app.reminders.due(now) == []
    [fired] = app.reminders.due(now + timedelta(minutes=16))
    assert fired["title"] == "Consulta"
    assert app.reminders.due(now + timedelta(minutes=17)) == []
    app.reminders.snooze(fired["id"], 10, now + timedelta(minutes=17))
    assert len(app.reminders.due(now + timedelta(minutes=28))) == 1


def test_lembrete_semanal_anda_para_a_proxima_data(app):
    start = date.today() + timedelta(days=1)
    app.events.create("Reunião", start, time(10), rrule="FREQ=WEEKLY", reminder_minutes=0)
    first = datetime.combine(start, time(10)).astimezone()
    assert len(app.reminders.due(first + timedelta(minutes=1))) == 1
    assert app.reminders.due(first + timedelta(days=3)) == []
    assert len(app.reminders.due(first + timedelta(days=7, minutes=1))) == 1


def test_sem_interface_o_lembrete_espera(app):
    app.has_listener = lambda: False
    app.tasks.create("Aviso", due_day=date.today() - timedelta(days=1))
    assert app.fire_reminders() == 0


def test_ferramentas_da_ia_com_desfazer(app):
    app.memory.store.create_entity("person", "João Lima")
    record = run(app, "criar_tarefa", {"titulo": "Ligar para o João", "prazo": "amanhã às 14h",
                                       "pessoas": ["João", "Fulana"]})
    assert record.status == "done", record.error
    assert record.result["data"] == (date.today() + timedelta(days=1)).isoformat()
    assert record.result["hora"] == "14:00" and record.result["pessoas_nao_encontradas"] == ["Fulana"]
    done = run(app, "alterar_tarefa", {"tarefa": "ligar", "status": "concluida"})
    assert done.status == "done" and app.tasks.list("open") == []
    asyncio.run(app.executor.undo(done.operation_id))
    assert [t["title"] for t in app.tasks.list("open")] == ["Ligar para o João"]
    assert run(app, "criar_tarefa", {"titulo": "Algo", "prazo": "quando der"}).status == "failed"

    marked = run(app, "criar_compromisso", {"titulo": "Almoço com João", "quando": "amanhã ao meio-dia"})
    assert marked.status == "done", marked.error
    assert marked.result["inicio"] == "12:00" and marked.result["fim"] == "13:00"
    moved = run(app, "atualizar_compromisso", {"compromisso": "almoço", "quando": "às 13h"})
    assert moved.status == "done", moved.error
    assert (moved.result["inicio"], moved.result["data"]) == ("13:00", marked.result["data"])
    asyncio.run(app.executor.undo(moved.operation_id))
    assert app.events.find("almoço")["start_time"] == "12:00"
    seen = run(app, "ver_agenda", {"de": "amanhã"})
    assert seen.result["total"] == 1
    asyncio.run(app.executor.undo(marked.operation_id))
    assert run(app, "ver_agenda", {"de": "amanhã"}).result["total"] == 0


def test_excluir_pede_confirmacao_para_a_ia(app):
    app.tasks.create("Importante")

    async def scenario():
        call = asyncio.create_task(app.executor.execute("excluir_tarefa", {"tarefa": "Importante"}, ToolContext()))
        await asyncio.sleep(0.05)
        app.executor.decide(app.executor.pending_ids[0], False)
        return await call

    assert asyncio.run(scenario()).status == "denied"
    assert len(app.tasks.list("open")) == 1


def test_mudar_o_horario_da_serie_nao_ressuscita_datas(app):
    start = date.today() + timedelta(days=1)
    event = app.events.create("Aula", start, time(9), rrule="FREQ=WEEKLY")
    window = (start, start + timedelta(days=20))
    occ = app.events.occurrences(*window)
    app.events.delete(event["id"], occurrence=occ[1]["occurrence"])
    app.events.update(event["id"], {"title": "Aula extra"}, occurrence=occ[2]["occurrence"])
    app.events.update(event["id"], {"start_time": time(10)})
    shown = app.events.occurrences(*window)
    assert [(o["title"], o["start_time"]) for o in shown] == [("Aula", "10:00"), ("Aula extra", "09:00")]


def test_excluir_a_serie_leva_as_datas_alteradas_e_volta_junto(app):
    start = date.today() + timedelta(days=1)
    event = app.events.create("Treino", start, time(9), rrule="FREQ=WEEKLY;COUNT=3")
    window = (start, start + timedelta(days=20))
    app.events.update(event["id"], {"start_time": time(11)},
                      occurrence=app.events.occurrences(*window)[1]["occurrence"])
    payload = app.events.delete(event["id"])
    assert app.events.occurrences(*window) == []
    app.events.restore(payload)
    assert len(app.events.occurrences(*window)) == 3


def test_adiar_repeticao_nao_perde_a_proxima(app):
    start = date.today() + timedelta(days=1)
    app.events.create("Diária", start, time(9), rrule="FREQ=DAILY", reminder_minutes=10)
    first = datetime.combine(start, time(8, 50)).astimezone()
    [fired] = app.reminders.due(first)
    app.reminders.snooze(fired["id"], 10, first)
    [again] = app.reminders.due(first + timedelta(minutes=10))
    assert "09:00" in again["body"] and again["id"] == fired["id"]
    assert len(app.reminders.due(first + timedelta(days=1))) == 1
    assert len(app.reminders.due(first + timedelta(days=2))) == 1


@pytest.mark.parametrize("phrase", ["{d} de {m} às 10h", "daqui a 3 dias às 10h", "{d:02d}/{n:02d} às 10h"])
def test_ia_remarca_o_dia_e_nao_so_a_hora(app, phrase):
    app.events.create("Reunião", date.today() + timedelta(days=1), time(9))
    target = date.today() + timedelta(days=3)
    months = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
              "outubro", "novembro", "dezembro"]
    when = phrase.format(d=target.day, m=months[target.month - 1], n=target.month)
    moved = run(app, "atualizar_compromisso", {"compromisso": "Reunião", "quando": when})
    assert moved.status == "done", moved.error
    assert (moved.result["data"], moved.result["inicio"]) == (target.isoformat(), "10:00")
