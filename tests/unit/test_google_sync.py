"""Sincronização com o Google Agenda contra um servidor simulado (nada sai do computador)."""

from __future__ import annotations

import asyncio
import json
from datetime import date, time, timedelta
from urllib.parse import unquote

import httpx
import pytest
from unit.test_productivity import FakeCredentials, FakeMemory

from struturaai.core.calendar import google
from struturaai.core.db.connection import open_database
from struturaai.core.db.migrate import migrate
from struturaai.core.events import EventBus
from struturaai.core.repositories.settings import SettingsRepository
from struturaai.core.tasks.service import ProductivityService


class FakeGoogle:
    def __init__(self):
        self.events: dict[str, dict] = {}
        self.changes: list[str] = []
        self.version = 0

    def put(self, event_id, **fields):
        self.version += 1
        item = {**self.events.get(event_id, {}), **fields, "id": event_id, "etag": f'"{self.version}"'}
        self.events[event_id] = item
        self.changes.append(event_id)
        return item

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = unquote(request.url.path)
        if path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "a", "expires_in": 3600, "refresh_token": "r"})
        if path.endswith("/calendarList"):
            return httpx.Response(200, json={"items": [{"id": "eu@x", "summary": "Pessoal", "primary": True,
                                                        "accessRole": "owner"}]})
        parts = path.split("/events")
        event_id = parts[1].strip("/")
        if request.method == "GET" and not event_id:
            token = request.url.params.get("syncToken")
            ids = self.changes[int(token):] if token else list(self.events)
            return httpx.Response(200, json={"items": [self.events[i] for i in dict.fromkeys(ids)],
                                             "nextSyncToken": str(len(self.changes))})
        if request.method == "GET":
            return httpx.Response(200, json=self.events[event_id])
        if request.method == "POST":
            return httpx.Response(200, json=self.put(f"g{len(self.events) + 1}", **json.loads(request.content)))
        if request.method == "PATCH":
            if request.headers.get("If-Match") != self.events[event_id]["etag"]:
                return httpx.Response(412)
            return httpx.Response(200, json=self.put(event_id, **json.loads(request.content)))
        self.put(event_id, status="cancelled")
        return httpx.Response(204)


@pytest.fixture
def setup(tmp_path):
    conn = open_database(tmp_path / "t.db")
    migrate(conn, None)
    settings = SettingsRepository(conn)
    settings.set_many({"calendar.google_client_id": "abc.apps.googleusercontent.com"})
    fake = FakeGoogle()
    service = ProductivityService(conn, EventBus(), settings, FakeMemory(conn),
                                  credentials=FakeCredentials({google.REFRESH_TOKEN: "r"}),
                                  transport=httpx.MockTransport(fake.handler))
    asyncio.run(service.sync.refresh_calendars(service.client()))
    cal = next(c for c in service.events.calendars() if c["source"] == "google")
    assert cal["sync_enabled"]
    yield service, fake, cal["id"]
    conn.close()


def sync(service):
    async def go():
        service._client = None          # cada asyncio.run tem o seu laço
        return await service.sync_now()

    service._sync_lock = asyncio.Lock()
    return asyncio.run(go())


DAY = date.today() + timedelta(days=3)


def remote_times(hour):
    return {"start": {"dateTime": f"{DAY}T{hour:02d}:00:00-03:00", "timeZone": "America/Sao_Paulo"},
            "end": {"dateTime": f"{DAY}T{hour + 1:02d}:00:00-03:00", "timeZone": "America/Sao_Paulo"}}


def test_recebe_envia_e_exclui_nos_dois_sentidos(setup):
    service, fake, cal = setup
    fake.put("r1", summary="Do Google", **remote_times(10))
    mine = service.events.create("Daqui", DAY, time(15), calendar_id=cal)
    totals = sync(service)
    assert totals["received"] == 1 and totals["sent"] == 1
    assert {o["title"] for o in service.events.occurrences(DAY, DAY)} == {"Do Google", "Daqui"}
    pushed = next(e for e in fake.events.values() if e["summary"] == "Daqui")
    assert "date" not in pushed["start"] and pushed["start"]["dateTime"].endswith("Z")

    fake.put("r1", summary="Mudou lá")
    service.events.delete(mine["id"])
    sync(service)
    assert [o["title"] for o in service.events.occurrences(DAY, DAY)] == ["Mudou lá"]
    assert pushed["id"] in fake.events and fake.events[pushed["id"]]["status"] == "cancelled"

    fake.put("r1", status="cancelled")
    sync(service)
    assert service.events.occurrences(DAY, DAY) == []


def test_compromisso_local_nao_e_enviado(setup):
    service, fake, _ = setup
    service.events.create("Particular", DAY, time(9))
    sync(service)
    assert fake.events == {}


@pytest.mark.parametrize("choice", ["local", "remote"])
def test_conflito_nao_sobrescreve_e_o_usuario_escolhe(setup, choice):
    service, fake, cal = setup
    mine = service.events.create("Original", DAY, time(15), calendar_id=cal)
    sync(service)
    [external] = fake.events
    fake.put(external, summary="Versão do Google")
    service.events.update(mine["id"], {"title": "Versão daqui"})
    assert sync(service)["conflicts"] == 1
    assert service.events.get(mine["id"])["title"] == "Versão daqui"
    assert fake.events[external]["summary"] == "Versão do Google"
    [conflict] = service.sync.conflicts()
    service.sync.resolve(conflict["id"], choice)
    sync(service)
    expected = "Versão daqui" if choice == "local" else "Versão do Google"
    assert service.events.get(mine["id"])["title"] == expected
    assert fake.events[external]["summary"] == expected
    assert service.sync.conflicts() == []


def test_serie_com_excecao_do_google(setup):
    service, fake, _ = setup
    fake.put("s1", summary="Série", recurrence=["RRULE:FREQ=WEEKLY;COUNT=3"], **remote_times(8))
    later = DAY + timedelta(days=7)
    fake.put("s1_x", summary="Série (remarcada)", recurringEventId="s1",
             originalStartTime={"dateTime": f"{later}T08:00:00-03:00"},
             start={"dateTime": f"{later}T11:00:00-03:00"}, end={"dateTime": f"{later}T12:00:00-03:00"})
    sync(service)
    shown = service.events.occurrences(DAY, DAY + timedelta(days=21))
    assert [o["title"] for o in shown] == ["Série", "Série (remarcada)", "Série"]


def test_pkce_e_endereco_de_autorizacao():
    verifier, challenge = google.pkce_pair()
    assert 43 <= len(verifier) <= 128 and "=" not in challenge
    url = google.auth_url("id", "http://127.0.0.1:1", challenge, "s")
    assert "code_challenge_method=S256" in url and "access_type=offline" in url


def test_retorno_do_navegador():
    loop = google.Loopback("segredo")
    assert httpx.get(loop.redirect_uri + "?state=outro&code=x").status_code == 404
    assert httpx.get(loop.redirect_uri + "?state=segredo&code=abc").status_code == 200
    assert loop.wait(2) == "abc"
