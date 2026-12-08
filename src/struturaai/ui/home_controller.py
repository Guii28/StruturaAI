"""Visão geral do dia e busca global (Ctrl+K) para a interface."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from struturaai.ui.controllers import AppController, _err_text
from struturaai.ui.core_link import CoreLink

# eventos do Core que mudam o que a Visão geral mostra
_REFRESH_ON = ("tasks.changed", "calendar.changed", "content.changed", "org.changed", "memory.changed",
               "documents.changed")


class HomeController(QObject):
    overviewChanged = Signal()
    resultsChanged = Signal()

    def __init__(self, link: CoreLink, app: AppController) -> None:
        super().__init__()
        self._link = link
        self._app = app
        self._overview: dict[str, Any] = {}
        self._results: list[dict[str, Any]] = []
        self._query = ""
        self._searching = False
        self._ms = 0.0
        self._refresh_timer = QTimer(self, singleShot=True, interval=400, timeout=self.refresh)
        self._search_timer = QTimer(self, singleShot=True, interval=120, timeout=self._run_search)
        # muda o dia (meia-noite) sem reabrir o app
        self._day_timer = QTimer(self, interval=10 * 60 * 1000, timeout=self.refresh)
        self._day_timer.start()
        link.ready.connect(self.refresh)
        link.event.connect(self._on_event)

    def _on_event(self, name: str, data: dict) -> None:
        if name in _REFRESH_ON:
            self._refresh_timer.start()

    # ------------------------------------------------------------------ visão geral
    @Property("QVariantMap", notify=overviewChanged)
    def overview(self) -> dict:
        return self._overview

    @Slot()
    def refresh(self) -> None:
        def done(v, err) -> None:
            if err:
                return       # o Core reinicia sozinho; a próxima mudança tenta de novo
            self._overview = v
            self.overviewChanged.emit()

        self._link.call("overview.get", None, done)

    # ------------------------------------------------------------------ busca global
    @Property("QVariantList", notify=resultsChanged)
    def results(self) -> list:
        return self._results

    @Property(str, notify=resultsChanged)
    def query(self) -> str:
        return self._query

    @Property(bool, notify=resultsChanged)
    def searching(self) -> bool:
        return self._searching

    @Property(float, notify=resultsChanged)
    def elapsedMs(self) -> float:
        return self._ms

    @Slot(str)
    def search(self, text: str) -> None:
        self._query = text
        if not text.strip():
            self._results, self._searching = [], False
            self._search_timer.stop()
            self.resultsChanged.emit()
            return
        self._searching = True
        self.resultsChanged.emit()
        self._search_timer.start()

    def _run_search(self) -> None:
        asked = self._query

        def done(v, err) -> None:
            if asked != self._query:     # chegou depois de outra letra: ignora
                return
            self._searching = False
            if err:
                self._results = []
                self._app.toast.emit("error", _err_text(err))
            else:
                self._results, self._ms = v["items"], v.get("ms", 0.0)
            self.resultsChanged.emit()

        self._link.call("search.global", {"query": asked, "limit": 30}, done)
