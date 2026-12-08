"""Tela de Tarefas: visões, agrupamento, filtros, criação em linguagem natural e detalhe com subtarefas."""

from __future__ import annotations

from datetime import date
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from struturaai.core.tasks.when import day_label, rrule_label
from struturaai.ui.controllers import AppController, _err_text
from struturaai.ui.core_link import CoreLink


def date_to_br(value: str) -> str:
    return f"{date.fromisoformat(value):%d/%m/%Y}" if value else ""


def br_to_date(value: str) -> str | None:
    """'07/12', '07/12/2026' ou '2026-12-07' -> AAAA-MM-DD. Vazio -> ''. Inválido -> None."""
    text = value.strip()
    if not text:
        return ""
    try:
        if "-" in text:
            return date.fromisoformat(text).isoformat()
        parts = [int(p) for p in text.split("/")]
        if len(parts) == 2:
            today = date.today()
            found = date(today.year, parts[1], parts[0])
            return (found if found >= today else date(today.year + 1, parts[1], parts[0])).isoformat()
        day, month, year = parts
        return date(year + 2000 if year < 100 else year, month, day).isoformat()
    except ValueError:
        return None


def br_to_time(value: str) -> str | None:
    """'14', '14h', '14h30', '14:30' -> HH:MM. Vazio -> ''. Inválido -> None."""
    text = value.strip().lower().replace("h", ":").rstrip(":")
    if not text:
        return ""
    try:
        hour, _, minute = text.partition(":")
        h, m = int(hour), int(minute or 0)
    except ValueError:
        return None
    return f"{h:02d}:{m:02d}" if 0 <= h < 24 and 0 <= m < 60 else None


class TasksController(QObject):
    changed = Signal()
    filtersChanged = Signal()
    detailChanged = Signal()
    optionsChanged = Signal()
    previewChanged = Signal()

    def __init__(self, link: CoreLink, app: AppController) -> None:
        super().__init__()
        self._link = link
        self._app = app
        self._groups: list = []
        self._counts: dict[str, int] = {}
        self._view = "today"
        self._group = "date"
        self._project = ""
        self._client = ""
        self._priority = ""
        self._query = ""
        self._selected = ""
        self._detail: dict[str, Any] = {}
        self._options: dict[str, list] = {"projects": [], "people": [], "spaces": []}
        self._preview = ""
        self._preview_text = ""
        self._loading = 0
        self._refresh = QTimer(self)
        self._refresh.setSingleShot(True)
        self._refresh.setInterval(200)
        self._refresh.timeout.connect(self.reload)
        self._clock = QTimer(self)          # "atrasada" e "hoje" mudam sozinhos com o tempo
        self._clock.setInterval(5 * 60 * 1000)
        self._clock.timeout.connect(self.reload)
        self._clock.start()
        link.ready.connect(self.reload)
        link.event.connect(self._on_event)

    def _on_event(self, name: str, data: dict) -> None:
        if name in ("tasks.changed", "memory.changed", "org.changed"):
            self._refresh.start()

    # ------------------------------------------------------------------ propriedades
    @Property("QVariantList", notify=changed)
    def groups(self) -> list:
        return self._groups

    @Property("QVariantMap", notify=changed)
    def counts(self) -> dict:
        return self._counts

    @Property(int, notify=changed)
    def total(self) -> int:
        return sum(len(g["items"]) for g in self._groups)

    @Property(str, notify=filtersChanged)
    def view(self) -> str:
        return self._view

    @Property(str, notify=filtersChanged)
    def groupBy(self) -> str:
        return self._group

    @Property(str, notify=filtersChanged)
    def projectFilter(self) -> str:
        return self._project

    @Property(str, notify=filtersChanged)
    def clientFilter(self) -> str:
        return self._client

    @Property(str, notify=filtersChanged)
    def priorityFilter(self) -> str:
        return self._priority

    @Property(str, notify=detailChanged)
    def selectedId(self) -> str:
        return self._selected

    @Property("QVariantMap", notify=detailChanged)
    def detail(self) -> dict:
        return self._detail

    @Property("QVariantList", notify=optionsChanged)
    def projects(self) -> list:
        return [{"id": "", "title": "Sem projeto"}, *self._options["projects"]]

    @Property("QVariantList", notify=optionsChanged)
    def clients(self) -> list:
        found = [p for p in self._options["people"] if p["type"] == "organization"]
        return [{"id": "", "title": "Todos os clientes"}, *found]

    @Property("QVariantList", notify=optionsChanged)
    def people(self) -> list:
        return self._options["people"]

    @Property(str, notify=previewChanged)
    def preview(self) -> str:
        return self._preview

    # ------------------------------------------------------------------ leitura
    @Slot()
    def reload(self) -> None:
        self._loading += 1
        ticket = self._loading

        def done(v, err) -> None:
            if ticket != self._loading or err:
                return
            self._groups, self._counts = v["groups"], v["counts"]
            self.changed.emit()

        self._link.call("tasks.list", {"view": self._view, "group": self._group, "project_id": self._project,
                                       "client_id": self._client, "priority": self._priority,
                                       "query": self._query}, done)

        def options(v, err) -> None:
            if not err and v != self._options:
                self._options = v
                self.optionsChanged.emit()

        self._link.call("tasks.options", None, options)
        if self._selected:
            self.select(self._selected)

    def _filter(self, name: str, value: str) -> None:
        if getattr(self, name) != value:
            setattr(self, name, value)
            self.filtersChanged.emit()
            self.reload()

    @Slot(str)
    def setView(self, view: str) -> None:
        self._filter("_view", view)

    @Slot(str)
    def setGroup(self, group: str) -> None:
        self._filter("_group", group)

    @Slot(str)
    def setProject(self, project_id: str) -> None:
        self._filter("_project", project_id)

    @Slot(str)
    def setClient(self, client_id: str) -> None:
        self._filter("_client", client_id)

    @Slot(str)
    def setPriority(self, priority: str) -> None:
        self._filter("_priority", priority)

    @Slot(str)
    def search(self, query: str) -> None:
        self._filter("_query", query.strip())

    @Slot(str)
    def select(self, task_id: str) -> None:
        self._selected = task_id
        if not task_id:
            self._detail = {}
            self.detailChanged.emit()
            return

        def done(v, err) -> None:
            if task_id != self._selected:
                return
            if err:
                self._selected, self._detail = "", {}
            else:
                task = v["task"]
                detail = {**task, "subtask_items": v["subtasks"], "due_br": date_to_br(task["due_day"])}
                if detail == self._detail:
                    return
                self._detail = detail
            self.detailChanged.emit()

        self._link.call("tasks.get", {"id": task_id}, done)

    # ------------------------------------------------------------------ criação rápida
    @Slot(str)
    def previewInput(self, text: str) -> None:
        """Mostra, enquanto o usuário digita, a data que será usada."""
        self._preview_text = text
        if not text.strip():
            self._set_preview("")
            return

        def done(v, err) -> None:
            if err or text != self._preview_text:
                return
            parts = []
            if v["day"]:
                parts.append(day_label(date.fromisoformat(v["day"]), date.today())
                             + f" ({date_to_br(v['day'])[:5]})")
            if v["time"]:
                parts.append(v["time"])
            if v["rrule"]:
                parts.append(rrule_label(v["rrule"]))
            self._set_preview(" · ".join(parts))

        self._link.call("tasks.parse", {"text": text}, done)

    def _set_preview(self, value: str) -> None:
        if value != self._preview:
            self._preview = value
            self.previewChanged.emit()

    def _do(self, method: str, params: dict, then=None, ok: str | None = None) -> None:
        def done(v, err) -> None:
            if err:
                self._app.toast.emit("error", _err_text(err))
                self.detailChanged.emit()       # devolve os campos ao valor salvo
                return
            if ok:
                self._app.toast.emit("info", ok)
            if then:
                then(v)
            self._refresh.start()

        self._link.call(method, params, done)

    @Slot(str, result=bool)
    def quickAdd(self, text: str) -> bool:
        text = text.strip()
        if not text:
            return False
        values: dict[str, Any] = {"title": text}
        if self._project:
            values["project_id"] = self._project
        if self._priority:
            values["priority"] = self._priority
        self._preview_text = ""
        self._set_preview("")

        def created(task) -> None:
            visible = {"today": task["due_day"] == date.today().isoformat(), "open": True,
                       "no_date": not task["due_day"]}.get(self._view, False)
            if not visible:
                when = task["due_label"] or "sem prazo"
                self._app.toast.emit("info", f"Tarefa criada ({when}).")

        # na visão Hoje, uma tarefa sem data digitada nasce para hoje
        if self._view in ("today", "tomorrow"):
            def with_default(v, err) -> None:
                if not err and not v["day"]:
                    today = date.today().toordinal() + (self._view == "tomorrow")
                    values["due_day"] = date.fromordinal(today).isoformat()
                self._do("tasks.create", {"values": values, "natural": True}, created)

            self._link.call("tasks.parse", {"text": text}, with_default)
        else:
            self._do("tasks.create", {"values": values, "natural": True}, created)
        return True

    @Slot(str, str)
    def addSubtask(self, parent_id: str, text: str) -> None:
        if text.strip():
            self._do("tasks.create", {"values": {"title": text.strip(), "parent_id": parent_id}, "natural": True})

    # ------------------------------------------------------------------ edição
    @Slot(str, "QVariantMap")
    def update(self, task_id: str, values: dict) -> None:
        self._do("tasks.update", {"id": task_id, "values": dict(values)})

    @Slot(str, bool)
    def setDone(self, task_id: str, done: bool) -> None:
        self.update(task_id, {"status": "done" if done else "pending"})

    @Slot(str, str, str)
    def setDue(self, task_id: str, day_br: str, time_text: str) -> None:
        day, at = br_to_date(day_br), br_to_time(time_text)
        if day is None or at is None:
            self._app.toast.emit("error", "Use a data como 15/03/2027 e a hora como 14:30.")
            self.detailChanged.emit()
            return
        if at and not day:
            day = date.today().isoformat()
        self.update(task_id, {"due_day": day, "due_time": at})

    @Slot(str, str)
    def addPerson(self, task_id: str, person_id: str) -> None:
        ids = [p["id"] for p in self._detail.get("people", [])]
        if person_id and person_id not in ids:
            self.update(task_id, {"people": [*ids, person_id]})

    @Slot(str, str)
    def removePerson(self, task_id: str, person_id: str) -> None:
        ids = [p["id"] for p in self._detail.get("people", []) if p["id"] != person_id]
        self.update(task_id, {"people": ids})

    @Slot(str)
    def remove(self, task_id: str) -> None:
        def after(_) -> None:
            if task_id == self._selected:
                self.select("")

        self._do("tasks.delete", {"id": task_id}, after, "Tarefa excluída. Você pode desfazer no histórico de ações.")
