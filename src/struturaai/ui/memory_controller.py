"""Tela de Memória: grafo, lista, busca, detalhes com edição, revisão e mesclagem.

O desenho do grafo é calculado aqui (força dirigida em numpy) e só o subgrafo pedido é carregado:
visão geral com os itens mais conectados ou a vizinhança de um item (1 ou 2 níveis).
"""

from __future__ import annotations

import hashlib
import math
from typing import Any

import numpy as np
from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from struturaai.ui.controllers import AppController, _err_text
from struturaai.ui.core_link import CoreLink

ICONS = {"person": "user", "organization": "building", "project": "projects", "place": "pin", "topic": "hash",
         "memory": "note", "conversation": "assistant"}


def _seed(node_id: str) -> tuple[float, float]:
    h = hashlib.md5(node_id.encode()).digest()
    return (h[0] / 255.0 - 0.5, h[1] / 255.0 - 0.5)


def force_layout(nodes: list[dict[str, Any]], edges: list[dict[str, Any]], *, previous: dict[str, tuple] | None = None,
                 center: str | None = None, iterations: int = 220, size: float | None = None) -> dict[str, tuple]:
    """Fruchterman-Reingold vetorizado. Posições anteriores são mantidas como ponto de partida
    (o grafo não "pula" quando muda) e o item central fica no meio."""
    n = len(nodes)
    if n == 0:
        return {}
    size = size or 170.0 * math.sqrt(n) + 120.0
    ids = [x["id"] for x in nodes]
    index = {nid: i for i, nid in enumerate(ids)}
    previous = previous or {}
    pos = np.array([previous.get(nid, (_seed(nid)[0] * size, _seed(nid)[1] * size)) for nid in ids], dtype=float)
    if n == 1:
        return {ids[0]: (0.0, 0.0)}
    pairs = np.array([(index[e["source"]], index[e["target"]]) for e in edges
                      if e["source"] in index and e["target"] in index], dtype=int).reshape(-1, 2)
    k = size / math.sqrt(n) * 0.9
    temp = size / 8
    fixed = index.get(center) if center else None
    known = np.array([nid in previous for nid in ids])
    if known.all():
        iterations = 40
        temp = size / 40
    for _ in range(iterations):
        delta = pos[:, None, :] - pos[None, :, :]
        dist = np.sqrt((delta ** 2).sum(-1)) + 1e-6
        rep = (k * k / dist ** 2)[:, :, None] * delta
        np.fill_diagonal(rep[:, :, 0], 0)
        np.fill_diagonal(rep[:, :, 1], 0)
        disp = rep.sum(1)
        if len(pairs):
            d = pos[pairs[:, 0]] - pos[pairs[:, 1]]
            dl = np.sqrt((d ** 2).sum(-1)) + 1e-6
            att = (dl / k)[:, None] * d
            np.add.at(disp, pairs[:, 0], -att)
            np.add.at(disp, pairs[:, 1], att)
        disp -= pos * 0.02  # leve gravidade: componentes soltos não fogem
        length = np.sqrt((disp ** 2).sum(-1)) + 1e-6
        pos += disp / length[:, None] * np.minimum(length, temp)[:, None]
        if fixed is not None:
            pos[fixed] = (0.0, 0.0)
        temp *= 0.97
    if fixed is None:
        pos -= pos.mean(0)
    return {nid: (float(pos[i, 0]), float(pos[i, 1])) for i, nid in enumerate(ids)}


class MemoryController(QObject):
    changed = Signal()
    graphChanged = Signal()
    listChanged = Signal()
    detailChanged = Signal()
    reviewChanged = Signal()
    searchChanged = Signal()
    openRequested = Signal()              # pedir à janela para mostrar a tela de Memória
    openConversationRequested = Signal(str)

    def __init__(self, link: CoreLink, app: AppController) -> None:
        super().__init__()
        self._link = link
        self._app = app
        self._stats: dict[str, Any] = {}
        self._nodes: list[dict[str, Any]] = []
        self._edges: list[dict[str, Any]] = []
        self._positions: dict[str, tuple] = {}
        self._center = ""
        self._depth = 1
        self._types: list[str] = []
        self._list: list[dict[str, Any]] = []
        self._query = ""
        self._results: list[dict[str, Any]] = []
        self._searching = False
        self._selected = ""
        self._detail: dict[str, Any] = {}
        self._suggestions: list[dict[str, Any]] = []
        self._review: list[dict[str, Any]] = []
        self._focus_on_select = False
        self._refresh = QTimer(self)
        self._refresh.setSingleShot(True)
        self._refresh.setInterval(400)
        self._refresh.timeout.connect(self._reload_views)
        link.ready.connect(self.reload)
        link.event.connect(self._on_event)
        app.settingsChanged.connect(lambda: self._link.call("memory.stats", None, self._set_stats))

    # ------------------------------------------------------------------ eventos
    def _on_event(self, name: str, data: dict) -> None:
        if name == "memory.changed":
            self._stats = {**self._stats, "counts": data.get("stats") or {}}
            self.changed.emit()
            self._refresh.start()
        elif name == "memory.index":
            self._stats = {**self._stats, "index": data}
            self.changed.emit()

    def _reload_views(self) -> None:
        self._load_graph()
        self._load_list()
        self._load_review()
        if self._selected:
            self.select(self._selected)

    @Slot()
    def reload(self) -> None:
        self._link.call("memory.stats", None, self._set_stats)
        self._reload_views()

    def _set_stats(self, v, err) -> None:
        if not err:
            self._stats = v
            self.changed.emit()

    # ------------------------------------------------------------------ propriedades
    @Property("QVariantMap", notify=changed)
    def stats(self) -> dict:
        return self._stats

    @Property("QVariantList", notify=changed)
    def types(self) -> list:
        return [{**t, "icon": ICONS.get(t["code"], "hash")} for t in self._stats.get("types", [])]

    @Property("QVariantList", notify=changed)
    def kinds(self) -> list:
        return self._stats.get("kinds", [])

    @Property("QVariantList", notify=changed)
    def relationTypes(self) -> list:
        return self._stats.get("relations", [])

    @Property(str, notify=changed)
    def summary(self) -> str:
        c = self._stats.get("counts") or {}
        parts = []
        for code, one, many in (("person", "pessoa", "pessoas"), ("organization", "empresa", "empresas"),
                                ("project", "projeto", "projetos"), ("place", "local", "locais"),
                                ("topic", "assunto", "assuntos"), ("memory", "informação", "informações")):
            n = c.get(code, 0)
            if n:
                parts.append(f"{n} {one if n == 1 else many}")
        return " · ".join(parts) if parts else "Nada registrado ainda"

    @Property("QVariantList", notify=graphChanged)
    def graphNodes(self) -> list:
        return self._nodes

    @Property("QVariantList", notify=graphChanged)
    def graphEdges(self) -> list:
        return self._edges

    @Property(str, notify=graphChanged)
    def center(self) -> str:
        return self._center

    @Property(int, notify=graphChanged)
    def depth(self) -> int:
        return self._depth

    @Property("QVariantList", notify=graphChanged)
    def typeFilter(self) -> list:
        return self._types

    @Property("QVariantList", notify=listChanged)
    def items(self) -> list:
        return self._list

    @Property(str, notify=searchChanged)
    def query(self) -> str:
        return self._query

    @Property("QVariantList", notify=searchChanged)
    def results(self) -> list:
        return self._results

    @Property(bool, notify=searchChanged)
    def searching(self) -> bool:
        return self._searching

    @Property(str, notify=detailChanged)
    def selectedId(self) -> str:
        return self._selected

    @Property("QVariantMap", notify=detailChanged)
    def detail(self) -> dict:
        return self._detail

    @Property("QVariantList", notify=reviewChanged)
    def suggestions(self) -> list:
        return self._suggestions

    @Property("QVariantList", notify=reviewChanged)
    def review(self) -> list:
        return self._review

    @Property(int, notify=reviewChanged)
    def reviewCount(self) -> int:
        return len(self._suggestions) + len(self._review)

    # ------------------------------------------------------------------ grafo
    def _load_graph(self) -> None:
        params = {"center": self._center or None, "depth": self._depth, "types": self._types or None,
                  "limit": 250}

        def done(v, err) -> None:
            if err:
                if self._center:   # o item central foi excluído: volta para a visão geral
                    self._center = ""
                    self._load_graph()
                return
            self._apply_graph(v)

        self._link.call("memory.graph", params, done)

    def _apply_graph(self, g: dict) -> None:
        layout = force_layout(g["nodes"], g["edges"], previous=self._positions, center=self._center or None)
        self._positions.update(layout)
        max_deg = max([n["degree"] for n in g["nodes"]] or [1]) or 1
        self._nodes = [{**n, "x": layout[n["id"]][0], "y": layout[n["id"]][1],
                        "icon": ICONS.get(n["type"], "hash"),
                        "radius": 17 + 11 * math.sqrt(n["degree"] / max_deg)} for n in g["nodes"]]
        idx = {n["id"]: i for i, n in enumerate(self._nodes)}
        self._edges = [{**e, "s": idx[e["source"]], "t": idx[e["target"]]} for e in g["edges"]
                       if e["source"] in idx and e["target"] in idx]
        self.graphChanged.emit()

    @Slot(int, float, float)
    def moveNode(self, index: int, x: float, y: float) -> None:
        """Arrastar um item no grafo (posição mantida enquanto a tela estiver aberta)."""
        if 0 <= index < len(self._nodes):
            self._nodes[index]["x"], self._nodes[index]["y"] = x, y
            self._positions[self._nodes[index]["id"]] = (x, y)

    @Slot(str)
    def focus(self, node_id: str) -> None:
        self._center = node_id
        self._load_graph()

    @Slot(int)
    def setDepth(self, depth: int) -> None:
        self._depth = max(1, min(depth, 3))
        self._load_graph()

    @Slot()
    def overview(self) -> None:
        self._center = ""
        self._load_graph()

    @Slot(str)
    def toggleType(self, code: str) -> None:
        self._types = [t for t in self._types if t != code] if code in self._types else [*self._types, code]
        self._load_graph()
        self._load_list()

    @Slot()
    def clearTypes(self) -> None:
        self._types = []
        self._load_graph()
        self._load_list()

    # ------------------------------------------------------------------ lista e busca
    def _load_list(self) -> None:
        def done(v, err) -> None:
            if not err:
                self._list = [{**n, "icon": ICONS.get(n["type"], "hash")} for n in v]
                self.listChanged.emit()

        self._link.call("memory.list", {"types": self._types or None, "limit": 500}, done)

    @Slot(str)
    def search(self, query: str) -> None:
        self._query = query.strip()
        if not self._query:
            self._results = []
            self._searching = False
            self.searchChanged.emit()
            return
        self._searching = True
        self.searchChanged.emit()
        q = self._query

        def done(v, err) -> None:
            if q != self._query:
                return
            self._searching = False
            self._results = [] if err else [{**h, "icon": ICONS.get(h["type"], "hash")} for h in v]
            self.searchChanged.emit()

        self._link.call("memory.search", {"query": q, "limit": 30}, done)

    # ------------------------------------------------------------------ detalhe
    @Slot(str)
    def select(self, node_id: str) -> None:
        self._selected = node_id
        if not node_id:
            self._detail = {}
            self.detailChanged.emit()
            return

        def done(v, err) -> None:
            if node_id != self._selected:
                return
            if err:
                self._selected = ""
                self._detail = {}
            else:
                v["node"]["icon"] = ICONS.get(v["node"]["type"], "hash")
                self._detail = v
                if self._focus_on_select:
                    self._focus_on_select = False
                    subject = (v.get("memory") or {}).get("subject_id")
                    target = subject if v["node"]["type"] == "memory" else node_id
                    if target and target != self._center:
                        self.focus(target)
            self.detailChanged.emit()

        self._link.call("memory.node.get", {"id": node_id, "include_inactive": True}, done)

    @Slot(str)
    def openNode(self, node_id: str) -> None:
        """Abre um item vindo de outra tela (ex.: fonte citada numa resposta)."""
        self.openRequested.emit()
        self._focus_on_select = True
        self.select(node_id)

    @Slot(str)
    def openConversation(self, conversation_id: str) -> None:
        self.openConversationRequested.emit(conversation_id)

    # ------------------------------------------------------------------ edição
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

    @Slot(str, str, str)
    def createEntity(self, type_: str, title: str, summary: str) -> None:
        self._do("memory.node.create", {"type": type_, "title": title, "summary": summary},
                 then=lambda v: self.select(v["id"]))

    @Slot(str, "QVariantMap")
    def updateNode(self, node_id: str, values: dict) -> None:
        self._do("memory.node.update", {"id": node_id, "values": dict(values)})

    @Slot(str)
    def deleteNode(self, node_id: str) -> None:
        def after(v) -> None:
            if node_id == self._selected:
                self.select("")

        self._do("memory.node.delete", {"id": node_id}, "Excluído. Você pode desfazer no histórico de ações.", after)

    @Slot(str, str)
    def addAlias(self, node_id: str, alias: str) -> None:
        if alias.strip():
            self._do("memory.alias.add", {"id": node_id, "alias": alias.strip()})

    @Slot(str, str)
    def removeAlias(self, node_id: str, alias: str) -> None:
        self._do("memory.alias.remove", {"id": node_id, "alias": alias})

    @Slot(str, str, str)
    def createFact(self, subject_id: str, kind: str, text: str) -> None:
        if text.strip():
            self._do("memory.fact.create", {"subject_id": subject_id or None, "kind": kind or "fact",
                                            "text": text.strip()})

    @Slot(str, str)
    def updateFact(self, fact_id: str, text: str) -> None:
        if text.strip():
            self._do("memory.fact.update", {"id": fact_id, "values": {"text": text.strip()}})

    @Slot(str, bool)
    def reviewFact(self, fact_id: str, accept: bool) -> None:
        self._do("memory.fact.review", {"id": fact_id, "accept": accept})

    @Slot(str, str, str)
    def addRelation(self, src: str, rel: str, dst: str) -> None:
        if src and rel and dst:
            self._do("memory.edge.create", {"src": src, "dst": dst, "rel": rel})

    @Slot(str)
    def removeRelation(self, edge_id: str) -> None:
        self._do("memory.edge.delete", {"id": edge_id})

    # ------------------------------------------------------------------ revisão
    def _load_review(self) -> None:
        def sug(v, err) -> None:
            if not err:
                self._suggestions = v
                self.reviewChanged.emit()

        def rev(v, err) -> None:
            if not err:
                self._review = v
                self.reviewChanged.emit()

        self._link.call("memory.suggestions", None, sug)
        self._link.call("memory.review.list", None, rev)

    @Slot(str, str)
    def merge(self, keep: str, other: str) -> None:
        self._do("memory.merge", {"keep": keep, "merge": other},
                 "Cadastros mesclados. Você pode desfazer no histórico.",
                 lambda v: self.select(keep))

    @Slot()
    def reindex(self) -> None:
        self._do("memory.reindex", {}, "Índice da memória reconstruído; os vetores são atualizados em segundo plano.",
                 lambda v: self._link.call("memory.stats", None, self._set_stats))

    @Slot(str)
    def dismissSuggestion(self, sid: str) -> None:
        self._do("memory.suggestion.dismiss", {"id": sid})
