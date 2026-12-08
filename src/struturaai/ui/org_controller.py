"""Telas de organização: Setores e espaços, Pessoas e empresas, Projetos (lista, kanban e calendário)."""

from __future__ import annotations

import calendar
from datetime import date
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from struturaai.ui.controllers import AppController, _err_text
from struturaai.ui.core_link import CoreLink

MONTHS = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
          "novembro", "dezembro")


def month_grid(year: int, month: int, projects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Semanas do mês (segunda a domingo) com os projetos que começam ou vencem em cada dia."""
    cal = calendar.Calendar(firstweekday=0)
    today = date.today().isoformat()
    days = []
    for d in cal.itermonthdates(year, month):
        iso = d.isoformat()
        items = [{"id": p["id"], "title": p["title"], "color": p["stage_color"], "kind": "due",
                  "done": p["is_done"]} for p in projects if p["due_date"] == iso]
        items += [{"id": p["id"], "title": p["title"], "color": p["stage_color"], "kind": "start",
                   "done": p["is_done"]} for p in projects if p["start_date"] == iso and p["due_date"] != iso]
        days.append({"date": iso, "day": d.day, "inMonth": d.month == month, "today": iso == today,
                     "items": items})
    return days


class OrgController(QObject):
    metaChanged = Signal()
    sectorsChanged = Signal()
    spacesChanged = Signal()
    spaceChanged = Signal()
    contactsChanged = Signal()
    contactChanged = Signal()
    projectsChanged = Signal()
    projectChanged = Signal()
    calendarChanged = Signal()
    pickChanged = Signal()

    def __init__(self, link: CoreLink, app: AppController) -> None:
        super().__init__()
        self._link = link
        self._app = app
        self._meta: dict[str, Any] = {}
        self._sectors: list[dict[str, Any]] = []
        self._sector = "*"               # "*" = todos, "" = sem setor
        self._spaces: list[dict[str, Any]] = []
        self._suggestions: list[dict[str, Any]] = []
        self._space_id = ""
        self._space: dict[str, Any] = {}
        self._all_spaces: list[dict[str, Any]] = []
        self._pick: list[dict[str, Any]] = []
        self._contacts: list[dict[str, Any]] = []
        self._contact_filter: dict[str, Any] = {"types": [], "query": "", "category": "", "clients_only": False}
        self._contact_id = ""
        self._contact: dict[str, Any] = {}
        self._projects: list[dict[str, Any]] = []
        self._project_filter: dict[str, Any] = {"query": "", "stage_ids": [], "client_id": "", "priority": "",
                                                "include_done": True, "sort": "due", "space_id": ""}
        self._project_id = ""
        self._project: dict[str, Any] = {}
        today = date.today()
        self._cal = (today.year, today.month)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self.reload)
        link.ready.connect(self.reload)
        link.event.connect(self._on_event)

    def _on_event(self, name: str, data: dict) -> None:
        if name in ("org.changed", "memory.changed", "conversation.changed", "conversation.deleted"):
            self._timer.start()

    def _call(self, method: str, params: dict | None, then, ok: str | None = None) -> None:
        def done(v, err) -> None:
            if err:
                self._app.toast.emit("error", _err_text(err))
                return
            if ok:
                self._app.toast.emit("info", ok)
            if then:
                then(v)

        self._link.call(method, params, done)

    @Slot()
    def reload(self) -> None:
        self._call("org.meta", None, self._set("_meta", self.metaChanged))
        self._call("org.sectors.list", None, self._set("_sectors", self.sectorsChanged))
        self._call("org.suggestions.list", None, self._set("_suggestions", self.spacesChanged))
        self._load_spaces()
        self._load_contacts()
        self._load_projects()
        if self._space_id:
            self.openSpace(self._space_id)
        if self._contact_id:
            self.openContact(self._contact_id)
        if self._project_id:
            self.openProject(self._project_id)

    def _set(self, attr: str, signal):
        def apply(v) -> None:
            setattr(self, attr, v)
            signal.emit()
        return apply

    # ================================================================== geral
    @Property("QVariantMap", notify=metaChanged)
    def meta(self) -> dict:
        return self._meta

    @Property("QVariantList", notify=metaChanged)
    def stages(self) -> list:
        return self._meta.get("stages", [])

    @Property("QVariantList", notify=pickChanged)
    def pickResults(self) -> list:
        return self._pick

    @Slot(str, "QVariantList")
    def pick(self, query: str, types: list) -> None:
        """Opções para escolher cliente, responsável ou membro (resultado em pickResults)."""
        def done(v) -> None:
            self._pick = v
            self.pickChanged.emit()

        self._call("org.pick", {"query": query, "types": list(types) or ["person", "organization"], "limit": 30},
                   done)

    # ================================================================== setores e espaços
    @Property("QVariantList", notify=sectorsChanged)
    def sectors(self) -> list:
        return self._sectors

    @Property(str, notify=spacesChanged)
    def sectorFilter(self) -> str:
        return self._sector

    @Property("QVariantList", notify=spacesChanged)
    def spaces(self) -> list:
        return self._spaces

    @Property("QVariantList", notify=spacesChanged)
    def allSpaces(self) -> list:
        return self._all_spaces

    @Property("QVariantList", notify=spacesChanged)
    def spaceSuggestions(self) -> list:
        return self._suggestions

    def _load_spaces(self) -> None:
        params = {} if self._sector == "*" else {"sector_id": self._sector}

        def done(v) -> None:
            self._spaces = v
            self.spacesChanged.emit()

        def all_done(v) -> None:
            self._all_spaces = v
            self.spacesChanged.emit()

        self._call("org.spaces.list", params, done)
        self._call("org.spaces.list", {}, all_done)

    @Slot(str)
    def setSectorFilter(self, sector_id: str) -> None:
        self._sector = sector_id
        self.spacesChanged.emit()
        self._load_spaces()

    @Slot(str, str)
    def createSector(self, name: str, description: str) -> None:
        self._call("org.sectors.create", {"name": name, "description": description},
                   lambda v: self.setSectorFilter(v["id"]))

    @Slot("QVariantList")
    def createSectors(self, names: list) -> None:
        self._call("org.sectors.create_many", {"names": list(names)}, None, "Setores criados")

    @Slot(str, "QVariantMap")
    def updateSector(self, sector_id: str, values: dict) -> None:
        self._call("org.sectors.update", {"id": sector_id, "values": dict(values)}, None)

    @Slot(str)
    def deleteSector(self, sector_id: str) -> None:
        def after(_v) -> None:
            if self._sector == sector_id:
                self.setSectorFilter("*")
        self._call("org.sectors.delete", {"id": sector_id}, after, "Setor excluído. Os espaços dele foram mantidos.")

    @Slot("QVariantMap")
    def createSpace(self, values: dict) -> None:
        self._call("org.spaces.create", dict(values), lambda v: self.openSpace(v["id"]), "Espaço criado")

    @Slot(str, "QVariantMap")
    def updateSpace(self, space_id: str, values: dict) -> None:
        self._call("org.spaces.update", {"id": space_id, "values": dict(values)}, None)

    @Slot(str)
    def deleteNode(self, node_id: str) -> None:
        def after(_v) -> None:
            if node_id == self._space_id:
                self.openSpace("")
            if node_id == self._contact_id:
                self.openContact("")
            if node_id == self._project_id:
                self.openProject("")
        self._call("org.node.delete", {"id": node_id}, after, "Excluído. Você pode desfazer no histórico de ações.")

    @Property(str, notify=spaceChanged)
    def spaceId(self) -> str:
        return self._space_id

    @Property("QVariantMap", notify=spaceChanged)
    def space(self) -> dict:
        return self._space

    @Slot(str)
    def openSpace(self, space_id: str) -> None:
        self._space_id = space_id
        if not space_id:
            self._space = {}
            self.spaceChanged.emit()
            return

        def done(v) -> None:
            if space_id == self._space_id:
                self._space = v
                self.spaceChanged.emit()

        self._link.call("org.spaces.get", {"id": space_id},
                        lambda v, e: done(v) if not e else self.openSpace(""))

    @Slot(str, str)
    def addMember(self, space_id: str, node_id: str) -> None:
        self._call("org.spaces.member.add", {"space_id": space_id, "node_id": node_id}, None)

    @Slot(str, str)
    def removeMember(self, space_id: str, node_id: str) -> None:
        self._call("org.spaces.member.remove", {"space_id": space_id, "node_id": node_id}, None)

    @Slot(str, str)
    def acceptSuggestion(self, sid: str, sector_id: str) -> None:
        self._call("org.suggestions.accept", {"id": sid, "sector_id": sector_id or None},
                   lambda v: self.openSpace(v["id"]), "Espaço criado")

    @Slot(str)
    def dismissSuggestion(self, sid: str) -> None:
        self._call("org.suggestions.dismiss", {"id": sid}, None)

    # ================================================================== pessoas e empresas
    @Property("QVariantList", notify=contactsChanged)
    def contacts(self) -> list:
        return self._contacts

    @Property("QVariantMap", notify=contactsChanged)
    def contactFilter(self) -> dict:
        return self._contact_filter

    def _load_contacts(self) -> None:
        f = self._contact_filter
        self._call("org.contacts.list", {"types": f["types"], "query": f["query"], "category": f["category"],
                                         "clients_only": f["clients_only"]},
                   self._set("_contacts", self.contactsChanged))

    @Slot(str, "QVariant")
    def setContactFilter(self, key: str, value: Any) -> None:
        self._contact_filter = {**self._contact_filter, key: value}
        self.contactsChanged.emit()
        self._load_contacts()

    @Property(str, notify=contactChanged)
    def contactId(self) -> str:
        return self._contact_id

    @Property("QVariantMap", notify=contactChanged)
    def contact(self) -> dict:
        return self._contact

    @Slot(str)
    def openContact(self, node_id: str) -> None:
        self._contact_id = node_id
        if not node_id:
            self._contact = {}
            self.contactChanged.emit()
            return

        def done(v, e) -> None:
            if e:
                self.openContact("")
            elif node_id == self._contact_id:
                self._contact = v
                self.contactChanged.emit()

        self._link.call("org.contacts.get", {"id": node_id}, done)

    @Slot(str, str, "QVariantMap")
    def createContact(self, type_: str, title: str, extra: dict) -> None:
        self._call("org.contacts.create", {"type": type_, "title": title, **dict(extra)},
                   lambda v: self.openContact(v["id"]), "Cadastro criado")

    @Slot(str, "QVariantMap")
    def updateContact(self, node_id: str, values: dict) -> None:
        self._call("org.contacts.update", {"id": node_id, "values": dict(values)}, None)

    @Slot(str, str, str, str)
    def addContactPoint(self, owner_id: str, kind: str, value: str, label: str) -> None:
        if value.strip():
            self._call("org.contact_point.add", {"owner_id": owner_id, "kind": kind, "value": value, "label": label},
                       None)

    @Slot(str, "QVariantMap")
    def updateContactPoint(self, cp_id: str, values: dict) -> None:
        self._call("org.contact_point.update", {"id": cp_id, "values": dict(values)}, None)

    @Slot(str)
    def removeContactPoint(self, cp_id: str) -> None:
        self._call("org.contact_point.remove", {"id": cp_id}, None)

    @Slot(str, str, str, str)
    def createField(self, applies_to: str, label: str, data_type: str, options: str) -> None:
        opts = [o.strip() for o in options.split(",") if o.strip()]
        self._call("org.fields.create", {"applies_to": applies_to, "label": label, "data_type": data_type,
                                         "options": opts}, None, "Campo criado")

    @Slot(str)
    def deleteField(self, field_id: str) -> None:
        self._call("org.fields.delete", {"id": field_id}, None, "Campo removido")

    @Slot(str, str, "QVariant")
    def setField(self, node_id: str, field_id: str, value: Any) -> None:
        self._call("org.fields.set", {"node_id": node_id, "field_id": field_id, "value": value}, None)

    # ================================================================== projetos
    @Property("QVariantList", notify=projectsChanged)
    def projects(self) -> list:
        return self._projects

    @Property("QVariantMap", notify=projectsChanged)
    def projectFilter(self) -> dict:
        return self._project_filter

    @Property("QVariantList", notify=projectsChanged)
    def kanban(self) -> list:
        cols = []
        for st in self._meta.get("stages", []):
            items = [p for p in self._projects if p["stage_id"] == st["id"]]
            items.sort(key=lambda p: (p["sort_order"], p["due_date"] or "9999"))
            cols.append({**st, "items": items})
        return cols

    def _load_projects(self) -> None:
        f = self._project_filter
        self._call("org.projects.list", {k: v for k, v in f.items() if v not in ("", [], None)} |
                   {"include_done": f["include_done"]}, self._set_projects)

    def _set_projects(self, v) -> None:
        self._projects = v
        self.projectsChanged.emit()
        self.calendarChanged.emit()

    @Slot(str, "QVariant")
    def setProjectFilter(self, key: str, value: Any) -> None:
        if hasattr(value, "toVariant"):
            value = value.toVariant()
        self._project_filter = {**self._project_filter, key: value}
        self.projectsChanged.emit()
        self._load_projects()

    @Property(str, notify=projectChanged)
    def projectId(self) -> str:
        return self._project_id

    @Property("QVariantMap", notify=projectChanged)
    def project(self) -> dict:
        return self._project

    @Slot(str)
    def openProject(self, pid: str) -> None:
        self._project_id = pid
        if not pid:
            self._project = {}
            self.projectChanged.emit()
            return

        def done(v, e) -> None:
            if e:
                self.openProject("")
            elif pid == self._project_id:
                self._project = v
                self.projectChanged.emit()

        self._link.call("org.projects.get", {"id": pid}, done)

    @Slot("QVariantMap")
    def createProject(self, values: dict) -> None:
        self._call("org.projects.create", dict(values), lambda v: self.openProject(v["id"]), "Projeto criado")

    @Slot(str, "QVariantMap")
    def updateProject(self, pid: str, values: dict) -> None:
        self._call("org.projects.update", {"id": pid, "values": dict(values)}, None)

    @Slot(str, str, int)
    def moveProject(self, pid: str, stage_id: str, position: int) -> None:
        """Kanban: muda o status e a posição dentro da coluna."""
        col = [p for p in self._projects if p["stage_id"] == stage_id and p["id"] != pid]
        col.sort(key=lambda p: (p["sort_order"], p["due_date"] or "9999"))
        position = max(0, min(position, len(col)))
        moved = next((p for p in self._projects if p["id"] == pid), None)
        if moved is None:
            return
        moved_local = {**moved, "stage_id": stage_id}
        col.insert(position, moved_local)
        for i, p in enumerate(col):   # resposta imediata na tela
            p["sort_order"] = (i + 1) * 10
        self._projects = [p for p in self._projects if p["id"] != pid] + [moved_local]
        for p in self._projects:
            for c in col:
                if c["id"] == p["id"]:
                    p["sort_order"] = c["sort_order"]
        self.projectsChanged.emit()
        for p in col:
            values: dict[str, Any] = {"sort_order": p["sort_order"]}
            if p["id"] == pid and moved["stage_id"] != stage_id:
                values["stage_id"] = stage_id
            self._link.call("org.projects.update", {"id": p["id"], "values": values},
                            lambda v, e: self._app.toast.emit("error", _err_text(e)) if e else None)

    @Slot(str, str)
    def createStage(self, label: str, color: str) -> None:
        self._call("org.stages.create", {"label": label, "color": color or None}, None, "Status criado")

    @Slot(str, "QVariantMap")
    def updateStage(self, stage_id: str, values: dict) -> None:
        self._call("org.stages.update", {"id": stage_id, "values": dict(values)}, None)

    @Slot(str, str)
    def archiveStage(self, stage_id: str, move_to: str) -> None:
        self._call("org.stages.archive", {"id": stage_id, "move_to": move_to},
                   lambda v: self._app.toast.emit("info", f"Status removido; {v['moved']} projeto(s) movidos"))

    @Slot("QVariantList")
    def reorderStages(self, ids: list) -> None:
        self._call("org.stages.reorder", {"ids": list(ids)}, None)

    # ------------------------------------------------------------------ calendário de projetos
    @Property(str, notify=calendarChanged)
    def calendarTitle(self) -> str:
        return f"{MONTHS[self._cal[1] - 1].capitalize()} de {self._cal[0]}"

    @Property("QVariantList", notify=calendarChanged)
    def calendarDays(self) -> list:
        return month_grid(self._cal[0], self._cal[1], self._projects)

    @Slot(int)
    def shiftMonth(self, delta: int) -> None:
        y, m = self._cal
        m += delta
        while m < 1:
            m += 12
            y -= 1
        while m > 12:
            m -= 12
            y += 1
        self._cal = (y, m)
        self.calendarChanged.emit()

    @Slot()
    def thisMonth(self) -> None:
        t = date.today()
        self._cal = (t.year, t.month)
        self.calendarChanged.emit()
