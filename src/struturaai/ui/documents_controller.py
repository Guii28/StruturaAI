"""Tela Documentos: pastas autorizadas, lista, busca, detalhe, associação a projetos e comparação.

Também alimenta a página de configurações (inclusive o estado da pesquisa na internet).
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

from struturaai.ui.controllers import AppController, _err_text
from struturaai.ui.core_link import CoreLink
from struturaai.ui.listmodel import DictListModel

ROLES = ["id", "title", "path", "folder", "root_id", "ext", "type_label", "size", "page_count", "status",
         "status_label", "error", "indexed_at", "modified"]
LIST_LIMIT = 300  # o mesmo limite de documents.list no Core
RELOAD_MS = 300
SEARCH_MS = 350


class DocumentsController(QObject):
    statusChanged = Signal()
    listChanged = Signal()
    searchChanged = Signal()
    detailChanged = Signal()
    compareChanged = Signal()
    compareFailed = Signal()
    researchChanged = Signal()
    openRequested = Signal()

    def __init__(self, link: CoreLink, app: AppController) -> None:
        super().__init__()
        self._link = link
        self._app = app
        self._stats: dict[str, Any] = {}
        self._roots: list[dict] = []
        self._projects: list[dict] = []
        self._documents = DictListModel(ROLES, parent=self)
        self._all: list[dict] = []
        self._root_filter = ""
        self._query = ""
        self._searching = False
        self._results: list[dict] = []
        self._selected = ""
        self._detail: dict[str, Any] = {}
        self._comparison: dict[str, Any] = {}
        self._comparing = False
        self._compare_pair: tuple[str, str] | None = None
        self._research: dict[str, Any] = {}

        # vários eventos seguidos (indexação) viram uma recarga só; o timer não é reiniciado,
        # para a tela continuar andando durante uma indexação longa
        self._reload_timer = QTimer(self)
        self._reload_timer.setSingleShot(True)
        self._reload_timer.setInterval(RELOAD_MS)
        self._reload_timer.timeout.connect(self._reload)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(SEARCH_MS)
        self._search_timer.timeout.connect(self._run_search)

        link.ready.connect(self._load)
        link.event.connect(self._on_event)

    # ------------------------------------------------------------------ carga
    def _load(self) -> None:
        self._reload()
        self._load_research()

    def _on_event(self, name: str, data: dict) -> None:
        # memory.changed: projetos podem ter sido criados, renomeados ou excluídos
        if name in ("documents.changed", "memory.changed"):
            if not self._reload_timer.isActive():
                self._reload_timer.start()
        elif name == "settings.changed":
            self._load_research()

    def _reload(self) -> None:
        self._link.call("documents.status", None, self._set_status)
        self._load_list()
        if self._selected:
            self._load_detail(self._selected, quiet=True)
        if self._query and not self._search_timer.isActive():
            self._run_search()

    def _set_status(self, value, err) -> None:
        if err:
            return
        if (value["stats"], value["roots"], value["projects"]) == (self._stats, self._roots, self._projects):
            return
        self._stats, self._roots, self._projects = value["stats"], value["roots"], value["projects"]
        if self._root_filter and not any(r["id"] == self._root_filter for r in self._roots):
            self._root_filter = ""
            self._set_documents(self._all)
            self.listChanged.emit()
        self.statusChanged.emit()

    def _load_list(self) -> None:
        wanted = self._root_filter

        def everything(v, err) -> None:
            if err:
                return
            changed = v != self._all
            self._all = v
            if not self._root_filter:
                changed = self._set_documents(v) or changed
            if changed:  # sem mudança, não mexe nas escolhas abertas na tela
                self.listChanged.emit()

        def filtered(v, err) -> None:
            if not err and wanted == self._root_filter and self._set_documents(v):
                self.listChanged.emit()

        self._link.call("documents.list", {}, everything)
        if wanted:
            self._link.call("documents.list", {"root_id": wanted}, filtered)

    def _set_documents(self, items: list[dict]) -> bool:
        """Atualiza no lugar quando só os estados mudaram, para a rolagem não voltar ao topo."""
        model = self._documents
        if [i["id"] for i in items] != [i["id"] for i in model.items]:
            model.set_items(items)
            return True
        for new, old in zip(items, list(model.items), strict=True):
            changes = {k: v for k, v in new.items() if old.get(k) != v}
            if changes:
                model.update(new["id"], changes)
        return False

    def _load_research(self) -> None:
        def done(v, err) -> None:
            if not err and v != self._research:
                self._research = v
                self.researchChanged.emit()

        self._link.call("research.status", None, done)

    # ------------------------------------------------------------------ propriedades
    @Property("QVariantMap", notify=statusChanged)
    def stats(self) -> dict:
        return self._stats

    @Property("QVariantList", notify=statusChanged)
    def roots(self) -> list:
        return self._roots

    @Property("QVariantList", notify=statusChanged)
    def projects(self) -> list:
        return self._projects

    @Property(str, notify=statusChanged)
    def summary(self) -> str:
        if not self._stats:
            return ""
        n, folders = self._stats.get("documents", 0), self._stats.get("roots", 0)
        parts = [f"{n} documento{'' if n == 1 else 's'} em {folders} pasta{'' if folders == 1 else 's'}"]
        pending = (self._stats.get("by_status") or {}).get("pending", 0)
        if pending:
            parts.append(f"{pending} na fila")
        return " · ".join(parts)

    @Property(QObject, constant=True)
    def documents(self) -> QObject:
        return self._documents

    @Property("QVariantList", notify=listChanged)
    def allDocuments(self) -> list:
        return self._all

    @Property(bool, notify=listChanged)
    def truncated(self) -> bool:
        return len(self._documents.items) >= LIST_LIMIT

    @Property(str, notify=listChanged)
    def rootFilter(self) -> str:
        return self._root_filter

    @Property(str, notify=searchChanged)
    def query(self) -> str:
        return self._query

    @Property(bool, notify=searchChanged)
    def searching(self) -> bool:
        return self._searching

    @Property("QVariantList", notify=searchChanged)
    def results(self) -> list:
        return self._results

    @Property(str, notify=detailChanged)
    def selectedId(self) -> str:
        return self._selected

    @Property("QVariantMap", notify=detailChanged)
    def detail(self) -> dict:
        return self._detail

    @Property("QVariantMap", notify=compareChanged)
    def comparison(self) -> dict:
        return self._comparison

    @Property(bool, notify=compareChanged)
    def comparing(self) -> bool:
        return self._comparing

    @Property("QVariantMap", notify=researchChanged)
    def research(self) -> dict:
        return self._research

    @Property("QVariantList", notify=researchChanged)
    def researchProviders(self) -> list:
        """Só os provedores prontos para uso."""
        return [p for p in self._research.get("providers", []) if p.get("configured")]

    # ------------------------------------------------------------------ lista e busca
    @Slot(str)
    def setRootFilter(self, root_id: str) -> None:
        root_id = "" if root_id == self._root_filter else root_id
        self._root_filter = root_id
        if not root_id:
            self._set_documents(self._all)
        else:
            self._set_documents([d for d in self._all if d["root_id"] == root_id])
        self.listChanged.emit()
        self._load_list()
        if self._query:
            self.search(self._query)

    @Slot(str)
    def search(self, text: str) -> None:
        self._query = text.strip()
        if not self._query:
            self._search_timer.stop()
            self._results = []
            self._searching = False
        else:
            self._searching = True
            self._search_timer.start()
        self.searchChanged.emit()

    def _run_search(self) -> None:
        query, root = self._query, self._root_filter
        if not query:
            return

        def done(v, err) -> None:
            if (query, root) != (self._query, self._root_filter):
                return
            self._searching = False
            if err:
                self._app.toast.emit("error", _err_text(err))
                self._results = []
            else:
                self._results = v
            self.searchChanged.emit()

        self._link.call("documents.search", {"query": query, "root_id": root or None, "limit": 30}, done)

    # ------------------------------------------------------------------ detalhe
    @Slot(str)
    def select(self, document_id: str) -> None:
        if document_id != self._selected:
            self._detail = {}
        self._selected = document_id
        self.detailChanged.emit()
        if document_id:
            self._load_detail(document_id)

    def _load_detail(self, document_id: str, quiet: bool = False) -> None:
        def done(v, err) -> None:
            if document_id != self._selected:
                return
            if err:
                self._selected, self._detail = "", {}
                if not quiet:
                    self._app.toast.emit("error", _err_text(err))
            elif v == self._detail:
                return
            else:
                self._detail = v
            self.detailChanged.emit()

        self._link.call("documents.get", {"id": document_id}, done)

    @Slot(str)
    def openDocument(self, document_id: str) -> None:
        """Abre um documento vindo de outra tela (ex.: fonte citada numa resposta)."""
        self.openRequested.emit()
        self.select(document_id)

    # ------------------------------------------------------------------ ações
    def _do(self, method: str, params: dict, ok: str | None = None, then: Callable | None = None) -> None:
        def done(v, err) -> None:
            if err:
                self._app.toast.emit("error", _err_text(err))
                self.statusChanged.emit()  # devolve os campos ao valor salvo
                return
            if ok:
                self._app.toast.emit("info", ok)
            if then:
                then(v)
            if not self._reload_timer.isActive():
                self._reload_timer.start()

        self._link.call(method, params, done)

    @Slot(str)
    def addRoot(self, folder: str) -> None:
        """Recebe o endereço devolvido pelo seletor de pastas (file:///...) ou um caminho."""
        path = QUrl(folder).toLocalFile() if folder.startswith("file:") else folder
        if path:
            self._do("documents.roots.add", {"path": os.path.normpath(path)},
                     "Pasta autorizada. Os arquivos são lidos em segundo plano.")

    @Slot(str)
    def removeRoot(self, root_id: str) -> None:
        self._do("documents.roots.remove", {"id": root_id},
                 "Pasta removida. Os arquivos continuam no seu computador.")

    @Slot(str, str)
    def setRootProject(self, root_id: str, project_id: str) -> None:
        self._do("documents.roots.project", {"id": root_id, "project_id": project_id or None})

    @Slot()
    @Slot(str)
    def rescan(self, root_id: str = "") -> None:
        self._do("documents.rescan", {"id": root_id or None}, "Procurando arquivos novos ou alterados…")

    @Slot(str)
    def reindex(self, document_id: str) -> None:
        self._do("documents.reindex", {"id": document_id}, "O documento vai ser lido de novo.")

    def _set_detail(self, value: dict) -> None:
        if value["id"] == self._selected:
            self._detail = value
            self.detailChanged.emit()

    @Slot(str, str)
    def link(self, document_id: str, node_id: str) -> None:
        if document_id and node_id:
            self._do("documents.link", {"id": document_id, "node_id": node_id}, then=self._set_detail)

    @Slot(str, str)
    def unlink(self, document_id: str, node_id: str) -> None:
        self._do("documents.unlink", {"id": document_id, "node_id": node_id}, then=self._set_detail)

    @Slot(str, str)
    def compare(self, a_id: str, b_id: str) -> None:
        if not a_id or not b_id:
            return
        pair = self._compare_pair = (a_id, b_id)
        self._comparison, self._comparing = {}, True
        self.compareChanged.emit()

        def done(v, err) -> None:
            if pair != self._compare_pair:
                return
            self._comparing = False
            if err:
                self._app.toast.emit("error", _err_text(err))
                self.compareFailed.emit()
            else:
                self._comparison = v
            self.compareChanged.emit()

        self._link.call("documents.compare", {"a": a_id, "b": b_id}, done)

    @Slot()
    def clearComparison(self) -> None:
        self._compare_pair = None
        self._comparison, self._comparing = {}, False
        self.compareChanged.emit()

    # ------------------------------------------------------------------ abrir no Windows
    def _with_path(self, document_id: str, folder: bool) -> None:
        """O caminho vem sempre do índice do Core, nunca de um texto da tela ou da IA."""

        def done(v, err) -> None:
            if err:
                self._app.toast.emit("error", _err_text(err))
                return
            path = v["folder"] if folder else v["path"]
            if not (os.path.isdir(path) if folder else os.path.isfile(path)):
                self._app.toast.emit("error", "A pasta não foi encontrada no disco." if folder
                                     else "O arquivo não foi encontrado no disco.")
            elif not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
                self._app.toast.emit("error", "O Windows não conseguiu abrir este item.")

        self._link.call("documents.get", {"id": document_id}, done)

    @Slot(str)
    def openFile(self, document_id: str) -> None:
        self._with_path(document_id, folder=False)

    @Slot(str)
    def openFolder(self, document_id: str) -> None:
        self._with_path(document_id, folder=True)
