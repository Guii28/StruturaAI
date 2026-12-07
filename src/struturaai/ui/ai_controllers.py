"""Controladores do Gerenciador de Inteligência, da central de permissões e do histórico de ações."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from struturaai.ui.controllers import AppController, _err_text
from struturaai.ui.core_link import CoreLink


class AiController(QObject):
    changed = Signal()
    testFinished = Signal(str, bool, str)  # função, ok, detalhe

    def __init__(self, link: CoreLink, app: AppController) -> None:
        super().__init__()
        self._link = link
        self._app = app
        self._functions: list[dict[str, Any]] = []
        self._testing: set[str] = set()
        link.ready.connect(self.reload)
        link.event.connect(self._on_event)

    def _on_event(self, name: str, data: dict) -> None:
        if name in ("ai.profiles.changed", "ollama.models", "ollama.status", "settings.changed"):
            self.reload()

    @Slot()
    def reload(self) -> None:
        self._link.call("ai.functions", None, self._apply)

    def _apply(self, value, err) -> None:
        if not err:
            self._functions = value
            self.changed.emit()

    @Property("QVariantList", notify=changed)
    def functions(self) -> list:
        return self._functions

    @Property("QStringList", notify=changed)
    def testing(self) -> list:
        return sorted(self._testing)

    @Slot(str, "QVariantMap")
    def updateProfile(self, function: str, values: dict) -> None:
        def done(v, err) -> None:
            if err:
                self._app.toast.emit("error", _err_text(err))
                self.changed.emit()
            else:
                self._apply(v["functions"], None)

        self._link.call("ai.profile.update", {"function": function, "values": dict(values)}, done)

    @Slot(str)
    def resetProfile(self, function: str) -> None:
        self._link.call("ai.profile.reset", {"function": function},
                        lambda v, e: self._apply(v["functions"], None) if not e else None)

    @Slot(str)
    def test(self, function: str) -> None:
        self._testing.add(function)
        self.changed.emit()

        def done(v, err) -> None:
            self._testing.discard(function)
            self.changed.emit()
            if err:
                self.testFinished.emit(function, False, _err_text(err))
            else:
                self.testFinished.emit(function, bool(v["ok"]), v["detail"])

        self._link.call("ai.test", {"function": function}, done)


class PermissionsController(QObject):
    changed = Signal()

    def __init__(self, link: CoreLink, app: AppController) -> None:
        super().__init__()
        self._link = link
        self._app = app
        self._items: list[dict[str, Any]] = []
        link.ready.connect(self.reload)
        link.event.connect(lambda n, d: self._set(d["items"]) if n == "permissions.changed" else None)

    def _set(self, items: list) -> None:
        self._items = items
        self.changed.emit()

    @Slot()
    def reload(self) -> None:
        self._link.call("permissions.list", None, lambda v, e: self._set(v) if not e else None)

    @Property("QVariantList", notify=changed)
    def items(self) -> list:
        return self._items

    @Slot(str, str)
    def setMode(self, category: str, mode: str) -> None:
        def done(v, err) -> None:
            if err:
                self._app.toast.emit("error", _err_text(err))
            else:
                self._set(v)

        self._link.call("permissions.set", {"category": category, "mode": mode}, done)

    @Slot()
    def reset(self) -> None:
        self._link.call("permissions.reset", None, lambda v, e: self._set(v) if not e else None)


class ActionsController(QObject):
    """Histórico de ações (auditoria), desfazer e confirmações pendentes."""

    changed = Signal()
    pendingChanged = Signal()

    def __init__(self, link: CoreLink, app: AppController) -> None:
        super().__init__()
        self._link = link
        self._app = app
        self._items: list[dict[str, Any]] = []
        self._pending: list[dict[str, Any]] = []
        link.ready.connect(self._load)
        link.event.connect(self._on_event)

    def _load(self) -> None:
        self.reload()
        self._link.call("actions.pending", None, lambda v, e: self._set_pending(v) if not e else None)

    def _set_pending(self, items: list) -> None:
        self._pending = items
        self.pendingChanged.emit()

    def _on_event(self, name: str, data: dict) -> None:
        if name == "action.recorded":
            op = data["operation"]
            idx = next((i for i, o in enumerate(self._items) if o["id"] == op["id"]), -1)
            if idx >= 0:
                self._items[idx] = op
            else:
                self._items.insert(0, op)
            self.changed.emit()
        elif name == "action.confirm_required":
            self._set_pending([*self._pending, data["operation"]])
        elif name == "action.confirm_closed":
            self._set_pending([o for o in self._pending if o["id"] != data["operation_id"]])

    @Slot()
    def reload(self) -> None:
        def done(v, err) -> None:
            if not err:
                self._items = v
                self.changed.emit()

        self._link.call("actions.list", {"limit": 200}, done)

    @Property("QVariantList", notify=changed)
    def items(self) -> list:
        return self._items

    @Property("QVariantList", notify=pendingChanged)
    def pending(self) -> list:
        return self._pending

    @Slot(str, bool)
    def decide(self, operation_id: str, approve: bool) -> None:
        self._set_pending([o for o in self._pending if o["id"] != operation_id])
        self._link.call("actions.decide", {"operation_id": operation_id, "approve": approve}, None)

    @Slot(str)
    def undo(self, operation_id: str) -> None:
        def done(v, err) -> None:
            if err:
                self._app.toast.emit("error", _err_text(err))
            else:
                self._app.toast.emit("info", "Ação desfeita")

        self._link.call("actions.undo", {"operation_id": operation_id}, done)
