"""Serviço de produtividade: junta tarefas, agenda e lembretes, avisa a interface e cuida do que roda sozinho
(disparo de lembretes e sincronização periódica com o Google Agenda)."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import time
from collections.abc import Callable
from datetime import date
from typing import Any

import httpx

from struturaai.core.calendar import google
from struturaai.core.calendar.reminders import ReminderStore
from struturaai.core.calendar.store import EventStore
from struturaai.core.calendar.sync import GoogleSync
from struturaai.core.events import EventBus
from struturaai.core.memory.service import MemoryService
from struturaai.core.org.store import OrgStore
from struturaai.core.repositories.settings import SettingsRepository
from struturaai.core.tasks import dates
from struturaai.core.tasks.links import Links
from struturaai.core.tasks.store import TaskStore

log = logging.getLogger(__name__)
REMINDER_POLL_S = 20.0
CONNECT_TIMEOUT_S = 300.0


class ProductivityService:
    def __init__(self, conn: sqlite3.Connection, bus: EventBus, settings: SettingsRepository,
                 memory: MemoryService, *, credentials: google.Credentials | None = None,
                 transport: httpx.AsyncBaseTransport | None = None,
                 has_listener: Callable[[], bool] = lambda: True) -> None:
        self.bus = bus
        self.settings = settings
        self.memory = memory
        self.org = OrgStore(memory.store)
        self.links = Links(memory.store, self.org)
        self.reminders = ReminderStore(conn)
        self.tasks = TaskStore(self.links, self.reminders)
        self.events = EventStore(self.links, self.reminders)
        self.sync = GoogleSync(self.events)
        self.credentials = credentials or google.WindowsCredentials()
        self.transport = transport
        self.has_listener = has_listener
        self.conn = conn
        self._client: google.GoogleClient | None = None
        self._loop_task: asyncio.Task | None = None
        self._connect_task: asyncio.Task | None = None
        self._loopback: google.Loopback | None = None
        self._sync_lock = asyncio.Lock()
        self._last_sync = 0.0
        self.google_error = ""
        self.syncing = False

    # ------------------------------------------------------------------ avisos
    def changed(self, kind: str) -> None:
        """kind: 'tasks' ou 'calendar'."""
        self.bus.emit(f"{kind}.changed", {})
        self.memory.changed(kind)
        self.memory.jobs.wake()

    # ------------------------------------------------------------------ ciclo
    def start(self) -> None:
        self._loop_task = asyncio.get_running_loop().create_task(self._loop())

    async def stop(self) -> None:
        if self._loopback is not None:
            self._loopback.done.set()
        for task in (self._loop_task, self._connect_task):
            if task:
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass
        if self._client:
            await self._client.aclose()

    async def _loop(self) -> None:
        while True:
            try:
                self.fire_reminders()
                minutes = self.settings.get_all()["calendar.sync_minutes"]
                if minutes and time.monotonic() - self._last_sync >= minutes * 60 and self._has_google_calendars():
                    await self.sync_now()
            except asyncio.CancelledError:
                raise
            except google.GoogleError as exc:
                log.warning("sincronização: %s", exc)
            except Exception:  # noqa: BLE001
                log.exception("falha na rotina de produtividade")
            await asyncio.sleep(REMINDER_POLL_S)

    def fire_reminders(self) -> int:
        # sem interface aberta o aviso se perderia: espera alguém para receber
        if not self.has_listener():
            return 0
        due = self.reminders.due()
        notify = self.settings.get_all()["calendar.notifications"]
        for item in due:
            self.bus.emit("calendar.reminder", {**item, "windows": notify})
        return len(due)

    # ------------------------------------------------------------------ entradas em português
    def quick_parse(self, text: str) -> dict[str, Any]:
        """O que o campo de criação rápida vai entender: título, data, hora e repetição."""
        p = dates.parse(text)
        return {"title": p.rest, "day": p.day.isoformat() if p.day else "",
                "time": f"{p.at:%H:%M}" if p.at else "", "end_time": f"{p.end:%H:%M}" if p.end else "",
                "rrule": p.rrule or ""}

    def options(self) -> dict[str, Any]:
        """Listas para os seletores das telas."""
        nodes = self.memory.store.list_nodes(["person", "organization"], "", 500)
        return {"projects": [{"id": p["id"], "title": p["title"]} for p in self.org.projects(sort="title")],
                "people": [{"id": n["id"], "title": n["title"], "type": n["type"]} for n in nodes],
                "spaces": [{"id": s["id"], "title": s["title"]} for s in self.org.spaces()]}

    # ------------------------------------------------------------------ Google
    def _client_id(self) -> str:
        return self.settings.get_all()["calendar.google_client_id"].strip()

    def client(self) -> google.GoogleClient:
        client_id = self._client_id()
        if self._client is None or self._client.client_id != client_id:
            self._client = google.GoogleClient(self.credentials, client_id, self.transport)
        return self._client

    def _connected(self) -> bool:
        return bool(self._client_id()) and bool(self.credentials.get(google.REFRESH_TOKEN))

    def _has_google_calendars(self) -> bool:
        return self.conn.execute("SELECT 1 FROM calendar WHERE source='google' AND sync_enabled=1").fetchone() \
            is not None and self._connected()

    def google_status(self) -> dict[str, Any]:
        return {"has_client_id": bool(self._client_id()),
                "has_secret": bool(self.credentials.get(google.CLIENT_SECRET)),
                "connected": self._connected(),
                "connecting": bool(self._connect_task and not self._connect_task.done()),
                "syncing": self.syncing, "error": self.google_error, "conflicts": self.sync.conflicts()}

    def _status_changed(self) -> None:
        self.bus.emit("calendar.google", self.google_status())

    def set_secret(self, secret: str) -> None:
        if secret.strip():
            self.credentials.set(google.CLIENT_SECRET, secret.strip())
        else:
            self.credentials.delete(google.CLIENT_SECRET)
        self._status_changed()

    def connect(self) -> str:
        """Começa a autorização e devolve o endereço que a interface abre no navegador."""
        if not self._client_id():
            raise google.GoogleError("Informe o ID do cliente do Google nas configurações do Calendário.")
        if self._connect_task and not self._connect_task.done():
            self._connect_task.cancel()
        if self._loopback is not None:
            self._loopback.done.set()
        verifier, challenge = google.pkce_pair()
        state = google.secrets.token_urlsafe(24)
        self._loopback = google.Loopback(state)
        url = google.auth_url(self._client_id(), self._loopback.redirect_uri, challenge, state)
        self.google_error = ""
        self._connect_task = asyncio.get_running_loop().create_task(self._finish_connect(self._loopback, verifier))
        return url

    async def _finish_connect(self, loopback: google.Loopback, verifier: str) -> None:
        try:
            code = await asyncio.to_thread(loopback.wait, CONNECT_TIMEOUT_S)
            await self.client().exchange_code(code, verifier, loopback.redirect_uri)
            await self.sync.refresh_calendars(self.client())
            self._connect_task = None
            self.changed("calendar")
            await self.sync_now()
        except google.GoogleError as exc:
            self.google_error = str(exc)
        finally:
            self._connect_task = None
            self._status_changed()

    async def disconnect(self) -> None:
        await self.client().disconnect()
        self.google_error = ""
        self.conn.execute("UPDATE calendar SET sync_enabled=0 WHERE source='google'")
        self.changed("calendar")
        self._status_changed()

    async def sync_now(self) -> dict[str, int]:
        async with self._sync_lock:
            self._last_sync = time.monotonic()
            self.syncing = True
            self._status_changed()
            try:
                totals = await self.sync.sync(self.client())
                self.google_error = ""
            except google.GoogleError as exc:
                self.google_error = str(exc)
                raise
            finally:
                self.syncing = False
                self._status_changed()
        if totals["received"] or totals["sent"] or totals["conflicts"]:
            self.changed("calendar")
        return totals

    # ------------------------------------------------------------------ calendário com tarefas
    def agenda(self, first: date, last: date, *, include_tasks: bool = True) -> dict[str, list]:
        tasks = []
        if include_tasks:
            for view in ("open", "done"):
                tasks += [t for t in self.tasks.list(view, limit=2000)
                          if t["due_day"] and first.isoformat() <= t["due_day"] <= last.isoformat()]
        return {"events": self.events.occurrences(first, last), "tasks": tasks}
