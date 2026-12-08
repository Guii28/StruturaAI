"""Vínculos comuns de tarefas e compromissos: projeto, pessoas/empresas e espaço."""

from __future__ import annotations

from typing import Any

from struturaai.core.db.connection import transaction
from struturaai.core.memory.search import Scope
from struturaai.core.memory.store import MemoryStore, NotFound
from struturaai.core.memory.text import name_similarity, normalize
from struturaai.core.org.store import OrgStore
from struturaai.shared.timeutil import utc_now_iso

LINKABLE = ("person", "organization", "project", "task", "event", "place", "topic")


class Links:
    def __init__(self, mem: MemoryStore, org: OrgStore) -> None:
        self.mem = mem
        self.org = org
        self.conn = mem.conn

    def title(self, node_id: str | None) -> str:
        if not node_id:
            return ""
        r = self.conn.execute("SELECT title FROM node WHERE id=? AND deleted_at IS NULL", (node_id,)).fetchone()
        return r[0] if r else ""

    def check_project(self, project_id: str | None) -> str | None:
        if not project_id:
            return None
        if self.mem.node(project_id)["type"] != "project":
            raise ValueError("o item escolhido não é um projeto")
        return project_id

    def space_for_project(self, project_id: str | None) -> str | None:
        if not project_id:
            return None
        spaces = self.org.spaces_of(project_id)
        return spaces[0]["id"] if spaces else None

    def client_of(self, project_id: str | None) -> str | None:
        if not project_id:
            return None
        r = self.conn.execute("SELECT client_org_id FROM project WHERE node_id=?", (project_id,)).fetchone()
        return r[0] if r else None

    def people(self, node_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT e.id AS edge_id, n.id, n.title, n.type, e.rel_type FROM edge e JOIN node n ON n.id=e.dst_id "
            "WHERE e.src_id=? AND e.rel_type IN ('involves','related_to') AND e.deleted_at IS NULL "
            "AND n.deleted_at IS NULL AND n.type<>'conversation' ORDER BY n.title", (node_id,))
        return [dict(r) for r in rows]

    def set_people(self, node_id: str, ids: list[str], *, actor: str) -> None:
        """Substitui os vínculos manuais (pessoas, empresas, outras tarefas...) do item."""
        wanted = []
        for i in dict.fromkeys(ids):
            node = self.mem.node(i)
            if node["type"] not in LINKABLE or i == node_id:
                raise ValueError("vínculo inválido")
            wanted.append((i, "involves" if node["type"] in ("person", "organization") else "related_to"))
        current = {p["id"]: p for p in self.people(node_id)}
        with transaction(self.conn):
            for other, p in current.items():
                if other not in {w[0] for w in wanted}:
                    self.mem.delete_edge(p["edge_id"], actor=actor)
            for other, rel in wanted:
                if other not in current:
                    self.mem.add_edge(node_id, other, rel, actor=actor)

    def set_project_edge(self, node_id: str, project_id: str | None, *, actor: str) -> None:
        with transaction(self.conn):
            self.conn.execute(
                "UPDATE edge SET deleted_at=? WHERE src_id=? AND rel_type='part_of' AND deleted_at IS NULL AND "
                "dst_id IN (SELECT id FROM node WHERE type='project') AND dst_id<>?",
                (utc_now_iso(), node_id, project_id or ""))
            if project_id:
                self.mem.add_edge(node_id, project_id, "part_of", actor=actor)

    def find(self, name: str, types: tuple[str, ...]) -> dict[str, Any]:
        """Item pelo nome. Aceita parte do nome ("Deivis" para "Deivis Souza"), mas nunca adivinha entre vários."""
        exact = self.mem.find_by_alias(name, types)
        if len(exact) == 1:
            return exact[0]
        words = normalize(name).split()
        close = [n for n in (exact or self.mem.candidates(name, types, limit=10))
                 if name_similarity(normalize(name), normalize(n["title"])) >= 0.75
                 or all(any(t.startswith(w) for t in normalize(n["title"]).split()) for w in words)]
        if not close:
            raise NotFound(name)
        if len(close) > 1:
            raise ValueError("há mais de um item com esse nome: " + "; ".join(n["title"] for n in close[:5]))
        return close[0]

    def scope(self, space_id: str) -> Scope:
        return Scope(space_id, self.org.scope_ids(space_id), self.title(space_id))

    @staticmethod
    def in_scope(scope: Scope | None, node_id: str, space_id: str | None, project_id: str | None) -> bool:
        if scope is None:
            return True
        if scope.allows_node(node_id, space_id):
            return True
        return not space_id and project_id is not None and project_id in scope.ids
