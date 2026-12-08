"""Tela de Calendário (dia, semana, mês e agenda), lembretes e conexão com o Google Agenda."""

from __future__ import annotations

import calendar as pycalendar
from datetime import date, timedelta
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

from struturaai.core.tasks.when import MONTH_NAMES, WD_SHORT, day_label
from struturaai.ui.controllers import AppController, _err_text
from struturaai.ui.core_link import CoreLink
from struturaai.ui.tasks_controller import br_to_date, br_to_time, date_to_br

VIEWS = ("day", "week", "month", "agenda")
AGENDA_DAYS = 60


def view_range(view: str, anchor: date) -> tuple[date, date]:
    """Primeiro e último dia mostrados. A semana começa no domingo."""
    if view == "day":
        return anchor, anchor
    if view == "week":
        first = anchor - timedelta(days=(anchor.weekday() + 1) % 7)
        return first, first + timedelta(days=6)
    if view == "month":
        start = anchor.replace(day=1)
        first = start - timedelta(days=(start.weekday() + 1) % 7)
        return first, first + timedelta(days=41)
    return anchor, anchor + timedelta(days=AGENDA_DAYS - 1)


def step(view: str, anchor: date, direction: int) -> date:
    if view == "day":
        return anchor + timedelta(days=direction)
    if view == "week":
        return anchor + timedelta(days=7 * direction)
    months = anchor.year * 12 + anchor.month - 1 + direction
    year, month = divmod(months, 12)
    return date(year, month + 1, min(anchor.day, pycalendar.monthrange(year, month + 1)[1]))


def range_title(view: str, anchor: date) -> str:
    month = MONTH_NAMES[anchor.month - 1]
    if view == "day":
        return f"{WD_SHORT[anchor.weekday()].capitalize()}, {anchor.day} de {month} de {anchor.year}"
    if view == "month":
        return f"{month.capitalize()} de {anchor.year}"
    first, last = view_range(view, anchor)
    if view == "agenda":
        return f"A partir de {first.day} de {MONTH_NAMES[first.month - 1]}"
    if first.month == last.month:
        return f"{first.day} a {last.day} de {month} de {anchor.year}"
    return f"{first.day}/{first.month} a {last.day}/{last.month}/{last.year}"


def _minutes(text: str) -> int:
    return int(text[:2]) * 60 + int(text[3:5])


def layout_day(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compromissos que se sobrepõem ficam lado a lado: define `lane` e `lanes` de cada um."""
    blocks.sort(key=lambda b: (b["from_min"], -b["to_min"]))
    cluster: list[dict] = []
    lanes: list[int] = []        # fim de cada coluna do grupo atual
    limit = -1

    def close() -> None:
        for b in cluster:
            b["lanes"] = len(lanes)

    for b in blocks:
        if cluster and b["from_min"] >= limit:
            close()
            cluster, lanes = [], []
        for i, end in enumerate(lanes):
            if b["from_min"] >= end:
                b["lane"], lanes[i] = i, b["to_min"]
                break
        else:
            b["lane"] = len(lanes)
            lanes.append(b["to_min"])
        cluster.append(b)
        limit = max(limit, b["to_min"])
    close()
    return blocks


def build_days(first: date, last: date, agenda: dict[str, list], today: date) -> list[dict[str, Any]]:
    """Um item por dia com os compromissos (inteiros, com horário) e as tarefas."""
    days = []
    current = first
    while current <= last:
        iso = current.isoformat()
        all_day, blocks = [], []
        for e in agenda.get("events", []):
            if not e["start_day"] <= iso <= e["end_day"]:
                continue
            item = {**e, "kind": "event"}
            if e["all_day"]:
                all_day.append(item)
                continue
            start = _minutes(e["start_time"]) if e["start_day"] == iso else 0
            end = _minutes(e["end_time"]) if e["end_day"] == iso else 24 * 60
            blocks.append({**item, "from_min": start, "to_min": max(end, start + 25)})
        tasks = [{**t, "kind": "task", "color": "", "start_time": t["due_time"], "end_time": ""}
                 for t in agenda.get("tasks", []) if t["due_day"] == iso]
        items = all_day + sorted(blocks + tasks, key=lambda x: x["start_time"] or "")
        days.append({"day": iso, "number": current.day, "weekday": WD_SHORT[current.weekday()],
                     "label": day_label(current, today), "br": date_to_br(iso), "today": current == today,
                     "all_day": all_day + [t for t in tasks if not t["due_time"]],
                     "blocks": layout_day(blocks), "timed_tasks": [t for t in tasks if t["due_time"]],
                     "items": items})
        current += timedelta(days=1)
    return days


class CalendarController(QObject):
    changed = Signal()
    viewChanged = Signal()
    calendarsChanged = Signal()
    googleChanged = Signal()
    remindersChanged = Signal()
    eventLoaded = Signal("QVariantMap")           # abrir o editor com estes dados
    notificationRequested = Signal(str, str)      # título, texto (notificação do Windows)

    def __init__(self, link: CoreLink, app: AppController) -> None:
        super().__init__()
        self._link = link
        self._app = app
        self._view = "week"
        self._view_chosen = False
        self._anchor = date.today()
        self._days: list = []
        self._calendars: list = []
        self._google: dict[str, Any] = {}
        self._reminders: list[dict[str, Any]] = []
        self._loading = 0
        self._refresh = QTimer(self)
        self._refresh.setSingleShot(True)
        self._refresh.setInterval(200)
        self._refresh.timeout.connect(self.reload)
        link.ready.connect(self.reload)
        link.ready.connect(self.refreshGoogle)
        link.event.connect(self._on_event)
        app.settingsChanged.connect(self._on_settings)

    def _on_settings(self) -> None:
        if not self._view_chosen:
            view = self._app.settings.get("calendar.default_view", "week")
            if view in VIEWS and view != self._view:
                self._view = view
                self.viewChanged.emit()
                self.reload()
        self.refreshGoogle()

    def _on_event(self, name: str, data: dict) -> None:
        if name in ("calendar.changed", "tasks.changed"):
            self._refresh.start()
        elif name == "calendar.google":
            self._google = data
            self.googleChanged.emit()
        elif name == "calendar.reminder":
            self._reminders = [r for r in self._reminders if r["id"] != data["id"]] + [dict(data)]
            self.remindersChanged.emit()
            if data.get("windows", True):
                self.notificationRequested.emit(data["title"], data["body"])

    # ------------------------------------------------------------------ propriedades
    @Property(str, notify=viewChanged)
    def view(self) -> str:
        return self._view

    @Property(str, notify=viewChanged)
    def anchor(self) -> str:
        return self._anchor.isoformat()

    @Property(str, notify=viewChanged)
    def title(self) -> str:
        return range_title(self._view, self._anchor)

    @Property(int, notify=viewChanged)
    def anchorMonth(self) -> int:
        return self._anchor.month

    @Property("QVariantList", notify=changed)
    def days(self) -> list:
        return self._days

    @Property("QVariantList", notify=changed)
    def agendaDays(self) -> list:
        return [d for d in self._days if d["items"]]

    @Property("QVariantList", notify=calendarsChanged)
    def calendars(self) -> list:
        return self._calendars

    @Property("QVariantList", notify=calendarsChanged)
    def writableCalendars(self) -> list:
        return [c for c in self._calendars
                if not c["read_only"] and (c["source"] == "local" or c["sync_enabled"])]

    @Property("QVariantMap", notify=googleChanged)
    def google(self) -> dict:
        return self._google

    @Property("QVariantList", notify=remindersChanged)
    def reminders(self) -> list:
        return self._reminders

    # ------------------------------------------------------------------ leitura e navegação
    @Slot()
    def reload(self) -> None:
        self._loading += 1
        ticket = self._loading
        first, last = view_range(self._view, self._anchor)

        def done(v, err) -> None:
            if ticket != self._loading or err:
                return
            self._days = build_days(first, last, v, date.today())
            self.changed.emit()

        self._link.call("calendar.agenda", {"first": first.isoformat(), "last": last.isoformat()}, done)

        def cals(v, err) -> None:
            if not err and v != self._calendars:
                self._calendars = v
                self.calendarsChanged.emit()

        self._link.call("calendar.calendars", None, cals)

    def _goto(self, view: str, anchor: date) -> None:
        self._view, self._anchor = view, anchor
        self._days = []
        self.viewChanged.emit()
        self.changed.emit()
        self.reload()

    @Slot(str)
    def setView(self, view: str) -> None:
        if view in VIEWS:
            self._view_chosen = True
            self._goto(view, self._anchor)

    @Slot()
    def next(self) -> None:
        self._goto(self._view, step(self._view, self._anchor, 1))

    @Slot()
    def previous(self) -> None:
        self._goto(self._view, step(self._view, self._anchor, -1))

    @Slot()
    def today(self) -> None:
        self._goto(self._view, date.today())

    @Slot(str)
    def openDay(self, day: str) -> None:
        self._view_chosen = True
        self._goto("day", date.fromisoformat(day))

    # ------------------------------------------------------------------ edição
    def _do(self, method: str, params: dict | None, then=None, ok: str | None = None) -> None:
        def done(v, err) -> None:
            if err:
                self._app.toast.emit("error", _err_text(err))
                return
            if ok:
                self._app.toast.emit("info", ok)
            if then:
                then(v)
            self._refresh.start()

        self._link.call(method, params, done)

    @Slot(str, str)
    def newEvent(self, day: str, time_text: str) -> None:
        """Abre o editor em branco para o dia (e hora) escolhido."""
        day = day or self._anchor.isoformat()
        end = ""
        if time_text:
            hour = min(int(time_text[:2]) + 1, 23)
            end = f"{hour:02d}:{time_text[3:5]}"
        minutes = self._app.settings.get("calendar.default_reminder_minutes", 15)
        self.eventLoaded.emit({
            "id": "", "title": "", "description": "", "location": "", "category": "",
            "start_br": date_to_br(day), "start_time": time_text, "end_br": date_to_br(day), "end_time": end,
            "calendar_id": "cal_local", "project_id": "", "rrule": "", "reminder_minutes": minutes,
            "people": [], "occurrence": "", "recurring": False, "read_only": False, "conflict_id": ""})

    @Slot(str, str)
    def editEvent(self, event_id: str, occurrence: str) -> None:
        shown = next((i for d in self._days for i in d["items"]
                      if i["kind"] == "event" and i["id"] == event_id and i["occurrence"] == occurrence), None)

        def done(v, err) -> None:
            if err:
                self._app.toast.emit("error", _err_text(err))
                return
            when = shown or v
            minutes = v["reminder_minutes"]
            self.eventLoaded.emit({
                **v, "start_br": date_to_br(when["start_day"]), "start_time": when["start_time"],
                "end_br": date_to_br(when["end_day"]), "end_time": when["end_time"],
                "project_id": v["project_id"] or "", "reminder_minutes": -1 if minutes is None else minutes,
                "occurrence": occurrence if v["rrule"] else "", "recurring": bool(v["rrule"]),
                "conflict_id": v["conflict_id"] or ""})

        self._link.call("calendar.event.get", {"id": event_id}, done)

    @Slot("QVariantMap", bool, result=bool)
    def saveEvent(self, form: dict, only_this: bool) -> bool:
        """Salva o editor. Devolve False (e mostra o motivo) se os campos não fazem sentido."""
        form = dict(form)
        start_day, end_day = br_to_date(form.get("start_br", "")), br_to_date(form.get("end_br", ""))
        start_time, end_time = br_to_time(form.get("start_time", "")), br_to_time(form.get("end_time", ""))
        if not form.get("title", "").strip():
            self._app.toast.emit("error", "Dê um nome ao compromisso.")
            return False
        if not start_day or end_day is None or start_time is None or end_time is None:
            self._app.toast.emit("error", "Use a data como 15/03/2027 e a hora como 14:30.")
            return False
        values = {k: form.get(k) for k in ("title", "description", "location", "calendar_id", "project_id",
                                           "rrule", "reminder_minutes", "people") if form.get(k) is not None}
        values.update(start_day=start_day, start_time=start_time, end_day=end_day or start_day,
                      end_time=end_time)
        if not start_time:
            values["end_time"] = ""
        if not form.get("id"):
            self._do("calendar.event.create", {"values": values})
            return True
        occurrence = form.get("occurrence") if only_this else ""
        if form.get("recurring") and not only_this:
            # editando a série a partir de uma data: a data inicial da série não muda
            # (mas a duração em dias é a que está no editor, para não encurtar eventos de vários dias)
            series = form.get("series_start_day")
            if series:
                span = date.fromisoformat(values["end_day"]) - date.fromisoformat(values["start_day"])
                values["start_day"] = series
                values["end_day"] = (date.fromisoformat(series) + span).isoformat()
            else:
                values.pop("start_day")
                values.pop("end_day")
            if not start_time:
                values.pop("start_time")
                values.pop("end_time")
        if only_this:
            values.pop("rrule", None)
        self._do("calendar.event.update", {"id": form["id"], "values": values, "occurrence": occurrence})
        return True

    @Slot(str, str)
    def deleteEvent(self, event_id: str, occurrence: str) -> None:
        self._do("calendar.event.delete", {"id": event_id, "occurrence": occurrence},
                 ok="Compromisso excluído. Você pode desfazer no histórico de ações.")

    @Slot(str, bool)
    def setTaskDone(self, task_id: str, done: bool) -> None:
        self._do("tasks.update", {"id": task_id, "values": {"status": "done" if done else "pending"}})

    @Slot(str, bool)
    def setCalendarVisible(self, calendar_id: str, visible: bool) -> None:
        self._do("calendar.calendar.update", {"id": calendar_id, "visible": visible})

    @Slot(str, bool)
    def setCalendarSync(self, calendar_id: str, enabled: bool) -> None:
        self._do("calendar.calendar.update", {"id": calendar_id, "sync_enabled": enabled},
                 then=lambda _: self.syncNow() if enabled else None)

    # ------------------------------------------------------------------ lembretes
    @Slot(str)
    def dismissReminder(self, reminder_id: str) -> None:
        self._reminders = [r for r in self._reminders if r["id"] != reminder_id]
        self.remindersChanged.emit()

    @Slot(str, int)
    def snoozeReminder(self, reminder_id: str, minutes: int) -> None:
        self.dismissReminder(reminder_id)
        self._do("calendar.reminder.snooze", {"id": reminder_id, "minutes": minutes})

    # ------------------------------------------------------------------ Google
    @Slot()
    def refreshGoogle(self) -> None:
        def done(v, err) -> None:
            if not err:
                self._google = v
                self.googleChanged.emit()

        self._link.call("calendar.google.status", None, done)

    @Slot(str)
    def saveSecret(self, secret: str) -> None:
        self._do("calendar.google.secret", {"secret": secret}, ok="Chave guardada no Windows.")

    @Slot()
    def connectGoogle(self) -> None:
        self._do("calendar.google.connect", None,
                 then=lambda v: QDesktopServices.openUrl(QUrl(v["url"])))

    @Slot()
    def disconnectGoogle(self) -> None:
        self._do("calendar.google.disconnect", None, ok="Google Agenda desconectado.")

    @Slot()
    def syncNow(self) -> None:
        self._do("calendar.google.sync", None)

    @Slot(str, str)
    def resolveConflict(self, conflict_id: str, choice: str) -> None:
        self._do("calendar.google.resolve", {"id": conflict_id, "choice": choice}, then=lambda _: self.syncNow())
