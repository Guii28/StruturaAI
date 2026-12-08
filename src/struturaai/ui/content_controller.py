"""Tela de Conteúdo: calendário editorial, kanban, listas e edição. As regras ficam no Core."""

from __future__ import annotations

import calendar
from datetime import date
from pathlib import PureWindowsPath
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

from struturaai.ui.controllers import AppController, _err_text
from struturaai.ui.core_link import CoreLink

MONTHS = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
          "novembro", "dezembro")
# arquivos que executam algo nunca são abertos pelo aplicativo (só a pasta)
RUNNABLE = {".exe", ".bat", ".cmd", ".com", ".msi", ".ps1", ".vbs", ".js", ".jse", ".wsf", ".scr", ".lnk", ".reg",
            ".hta", ".jar", ".py", ".pyw", ".cpl", ".msc", ".url", ".vbe", ".wsh", ".psm1"}


def date_text(value: str) -> str:
    """AAAA-MM-DD[THH:MM] -> DD/MM/AAAA [HH:MM] (o mesmo formato aceito de volta)."""
    if not value:
        return ""
    day, _, hour = value.partition("T")
    y, m, d = day.split("-")
    return f"{d}/{m}/{y}" + (f" {hour}" if hour else "")


def decorate(item: dict[str, Any]) -> dict[str, Any]:
    out = {**item}
    for k in ("planned_at", "publish_at", "published_at"):
        out[f"{k}_text"] = date_text(item.get(k, ""))
    out["subtitle"] = " · ".join(x for x in (item.get("client_title"), item.get("platform"), item.get("format")) if x)
    return out


def month_grid(year: int, month: int, items: list[dict[str, Any]], today: date) -> list[dict[str, Any]]:
    """Semanas completas (segunda a domingo). Sem data de publicação, usa a de planejamento."""
    by_day: dict[str, list[dict[str, Any]]] = {}
    for it in items:
        when = it.get("publish_at") or it.get("planned_at")
        if when:
            by_day.setdefault(when[:10], []).append(
                {**it, "planned_only": not it.get("publish_at"), "time": when[11:16]})
    cells = []
    for day in calendar.Calendar(firstweekday=0).itermonthdates(year, month):
        entries = sorted(by_day.get(day.isoformat(), []), key=lambda i: (i["time"] or "99", i["title"].lower()))
        cells.append({"iso": day.isoformat(), "day": day.day, "in_month": day.month == month,
                      "today": day == today, "items": entries})
    return cells


class ContentController(QObject):
    changed = Signal()          # metadados e filtros
    itemsChanged = Signal()
    detailChanged = Signal()
    formReset = Signal()        # o formulário deve ser recarregado (outro item ou salvo)

    def __init__(self, link: CoreLink, app: AppController) -> None:
        super().__init__()
        self._link = link
        self._app = app
        self._meta: dict[str, Any] = {}
        self._items: list[dict[str, Any]] = []
        self._counts: dict[str, int] = {}
        self._client = ""
        self._query = ""
        today = date.today()
        self._year, self._month = today.year, today.month
        self._selected = ""     # "" fechado, "new" novo, ou o ID
        self._detail: dict[str, Any] = {}
        self._draft_day = ""
        self._refresh = QTimer(self)
        self._refresh.setSingleShot(True)
        self._refresh.setInterval(250)
        self._refresh.timeout.connect(self.reload)
        link.ready.connect(self.reload)
        link.event.connect(self._on_event)

    def _on_event(self, name: str, data: dict) -> None:
        # cadastros novos ou renomeados (clientes, projetos, pessoas) chegam por memory.changed
        if name in ("content.changed", "memory.changed"):
            self._refresh.start()

    @Slot()
    def reload(self) -> None:
        def meta(v, err) -> None:
            if not err:
                self._meta = v
                self.changed.emit()

        self._link.call("content.meta", None, meta)
        self._load_items()
        if self._selected and self._selected != "new":
            self._load_detail(self._selected, reset=False)

    def _load_items(self) -> None:
        client, query = self._client, self._query

        def done(v, err) -> None:
            if err or client != self._client or query != self._query:
                return
            self._items = [decorate(i) for i in v["items"]]
            self._counts = v["counts"]
            self.itemsChanged.emit()

        self._link.call("content.list", {"client_id": client, "query": query}, done)

    # ------------------------------------------------------------------ propriedades
    @Property("QVariantMap", notify=changed)
    def meta(self) -> dict:
        return self._meta

    @Property("QVariantList", notify=changed)
    def stages(self) -> list:
        return self._meta.get("stages", [])

    @Property(str, notify=changed)
    def clientId(self) -> str:
        return self._client

    @Property(str, notify=changed)
    def monthTitle(self) -> str:
        return f"{MONTHS[self._month - 1].capitalize()} de {self._year}"

    @Property("QVariantMap", notify=itemsChanged)
    def counts(self) -> dict:
        return self._counts

    @Property("QVariantList", notify=itemsChanged)
    def items(self) -> list:
        return self._items

    @Property("QVariantList", notify=itemsChanged)
    def awaiting(self) -> list:
        return [i for i in self._items if i["stage_code"] == "awaiting_approval"]

    @Property("QVariantList", notify=itemsChanged)
    def overdue(self) -> list:
        return [i for i in self._items if i["overdue"]]

    @Property("QVariantList", notify=itemsChanged)
    def published(self) -> list:
        return sorted((i for i in self._items if i["is_published"]), key=lambda i: i["published_at"], reverse=True)

    @Property("QVariantList", notify=itemsChanged)
    def history(self) -> list:
        """Histórico de publicações, agrupado por mês."""
        groups: list[dict[str, Any]] = []
        for it in self.published:
            key = it["published_at"][:7]
            if not groups or groups[-1]["key"] != key:
                y, m = key.split("-")
                groups.append({"key": key, "title": f"{MONTHS[int(m) - 1].capitalize()} de {y}", "items": []})
            groups[-1]["items"].append(it)
        return groups

    @Property("QVariantList", notify=itemsChanged)
    def columns(self) -> list:
        return [{**s, "items": [i for i in self._items if i["stage_id"] == s["id"]]} for s in self.stages]

    @Property("QVariantList", notify=itemsChanged)
    def days(self) -> list:
        return month_grid(self._year, self._month, self._items, date.today())

    @Property(str, notify=detailChanged)
    def selectedId(self) -> str:
        return self._selected

    @Property("QVariantMap", notify=detailChanged)
    def detail(self) -> dict:
        return self._detail

    # ------------------------------------------------------------------ filtros e navegação
    @Slot(str)
    def setClient(self, client_id: str) -> None:
        if client_id != self._client:
            self._client = client_id
            self.changed.emit()
            self._load_items()

    @Slot(str)
    def search(self, query: str) -> None:
        if query.strip() != self._query:
            self._query = query.strip()
            self._load_items()

    @Slot(int)
    def shiftMonth(self, offset: int) -> None:
        if offset == 0:
            today = date.today()
            self._year, self._month = today.year, today.month
        else:
            total = self._year * 12 + self._month - 1 + offset
            self._year, self._month = total // 12, total % 12 + 1
        self.changed.emit()
        self.itemsChanged.emit()

    # ------------------------------------------------------------------ detalhe e edição
    def _load_detail(self, content_id: str, *, reset: bool) -> None:
        def done(v, err) -> None:
            if content_id != self._selected:
                return
            if err:
                self.close()
                return
            self._detail = decorate(v)
            self.detailChanged.emit()
            if reset:
                self.formReset.emit()

        self._link.call("content.get", {"id": content_id}, done)

    @Slot(str)
    def select(self, content_id: str) -> None:
        self._selected = content_id
        self._detail = {}
        self.detailChanged.emit()
        self._load_detail(content_id, reset=True)

    @Slot()
    @Slot(str)
    def startNew(self, day_iso: str = "") -> None:
        self._selected = "new"
        self._detail = {"client_id": self._client or None, "publish_at_text": date_text(day_iso), "files": [],
                        "history": []}
        self.detailChanged.emit()
        self.formReset.emit()

    @Slot()
    def close(self) -> None:
        self._selected = ""
        self._detail = {}
        self.detailChanged.emit()

    def _do(self, method: str, params: dict, ok: str | None = None, then=None) -> None:
        def done(v, err) -> None:
            if err:
                self._app.toast.emit("error", _err_text(err))
                return
            if ok:
                self._app.toast.emit("info", ok)
            if then:
                then(v)

        self._link.call(method, params, done)

    @Slot("QVariantMap")
    def save(self, values: dict) -> None:
        values = dict(values)
        if self._selected == "new":
            self._do("content.create", {"values": values}, "Conteúdo criado.", lambda v: self.select(v["id"]))
        elif self._selected:
            cid = self._selected
            self._do("content.update", {"id": cid, "values": values}, "Salvo.",
                     lambda v: self._load_detail(cid, reset=True) if cid == self._selected else None)

    @Slot(str, str)
    @Slot(str, str, str)
    def move(self, content_id: str, stage_id: str, note: str = "") -> None:
        self._do("content.move", {"id": content_id, "stage_id": stage_id, "note": note})

    def _stage_id(self, code: str) -> str:
        return next((s["id"] for s in self.stages if s["code"] == code), "")

    @Slot(str)
    def approve(self, content_id: str) -> None:
        self.move(content_id, self._stage_id("approved"), "Aprovado")

    @Slot(str, str)
    def requestChanges(self, content_id: str, note: str) -> None:
        """Volta para revisão (ou, se a etapa foi removida, para a anterior à aprovação)."""
        target = self._stage_id("review")
        if not target:
            ids = [s["id"] for s in self.stages]
            at = ids.index(self._stage_id("awaiting_approval"))
            target = ids[max(0, at - 1)]
        self.move(content_id, target, note.strip() or "Ajustes pedidos")

    @Slot(str)
    def deleteContent(self, content_id: str) -> None:
        def after(_v) -> None:
            if content_id == self._selected:
                self.close()

        self._do("content.delete", {"id": content_id}, "Excluído. Você pode desfazer no histórico de ações.", after)

    # ------------------------------------------------------------------ arquivos
    @Slot(str)
    def addFile(self, path_or_url: str) -> None:
        if not self._selected or self._selected == "new" or not path_or_url.strip():
            return
        text = path_or_url.strip()
        if text.startswith("file:"):
            text = QUrl(text).toLocalFile()
        self._do("content.file.add", {"id": self._selected, "path": str(PureWindowsPath(text.strip('"')))})

    @Slot(str)
    def removeFile(self, file_id: str) -> None:
        self._do("content.file.remove", {"file_id": file_id})

    @Slot(str)
    def openFile(self, path: str) -> None:
        if PureWindowsPath(path).suffix.lower().rstrip(". ") in RUNNABLE:
            self._app.toast.emit("info", "Programas e scripts não são abertos daqui; abrindo a pasta.")
            self.openFolder(path)
        elif not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
            self._app.toast.emit("error", "Não foi possível abrir o arquivo.")

    @Slot(str)
    def openFolder(self, path: str) -> None:
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(PureWindowsPath(path).parent))):
            self._app.toast.emit("error", "Não foi possível abrir a pasta.")

    # ------------------------------------------------------------------ etapas
    @Slot(str)
    def addStage(self, label: str) -> None:
        if label.strip():
            self._do("content.stage.create", {"label": label.strip()})

    @Slot(str, str)
    def renameStage(self, stage_id: str, label: str) -> None:
        if label.strip():
            self._do("content.stage.update", {"id": stage_id, "values": {"label": label.strip()}})

    @Slot(str, int)
    def shiftStage(self, stage_id: str, offset: int) -> None:
        self._do("content.stage.shift", {"id": stage_id, "offset": offset})

    @Slot(str, str)
    def removeStage(self, stage_id: str, move_to: str) -> None:
        self._do("content.stage.remove", {"id": stage_id, "move_to": move_to}, "Etapa removida.")
