"""Organização (Fase 4): setores, espaços, pessoas, empresas, contatos, campos personalizados e projetos.

Pessoas, empresas, projetos e espaços são nós do grafo (tabela `node`) com uma linha tipada. Vínculos
(trabalha em, cliente de, responsável por, faz parte do espaço) são arestas. Toda alteração vai para o
`change_log`, com o autor (usuário ou IA).
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date
from typing import Any

import orjson

from struturaai.core.db.connection import transaction
from struturaai.core.memory.store import TYPE_LABELS, LockedError, MemoryStore, NotFound
from struturaai.core.memory.text import name_similarity, normalize
from struturaai.shared.ids import new_id
from struturaai.shared.timeutil import utc_now_iso

SPACE_KINDS = ("client", "company", "project", "personal", "study", "group", "other")
SPACE_KIND_LABELS = {"client": "Cliente", "company": "Empresa", "project": "Projeto", "personal": "Pessoal",
                     "study": "Estudos", "group": "Grupo", "other": "Outro"}
CONTACT_KINDS = ("phone", "email", "address", "site", "social", "other")
CONTACT_LABELS = {"phone": "Telefone", "email": "E-mail", "address": "Endereço", "site": "Site",
                  "social": "Rede social", "other": "Outro"}
FIELD_TYPES = ("text", "number", "date", "choice", "bool", "url")
PRIORITIES = ("low", "normal", "high", "urgent")
PRIORITY_LABELS = {"low": "Baixa", "normal": "Normal", "high": "Alta", "urgent": "Urgente"}
PRIORITY_RANK = {"urgent": 0, "high": 1, "normal": 2, "low": 3}
CONTACT_TYPES = ("person", "organization")
# exemplos da especificação, oferecidos (nunca criados sozinhos) quando ainda não há setores
SUGGESTED_SECTORS = ("Empresas que atendo", "Clientes", "Amigos", "Trabalho", "DeMolay", "Projetos pessoais",
                     "Estudos", "Finanças", "Ideias")
SAME_SPACE = 0.92
SIMILAR_SPACE = 0.8
STRUCTURAL = {"in_space", "space_includes", "space_of", "has_space"}


class DuplicateError(Exception):
    def __init__(self, existing: dict[str, Any], similar: bool = False) -> None:
        super().__init__(existing["title"])
        self.existing = existing
        self.similar = similar


def _clean(text: Any, limit: int = 200) -> str:
    return " ".join(str(text or "").split())[:limit]


def _date(value: Any) -> str | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError as exc:
        raise ValueError(f"data inválida: {value} (use AAAA-MM-DD)") from exc


def contact_key(kind: str, value: str) -> str:
    """Forma comparável de um contato: só dígitos para telefone, minúsculas para e-mail e site."""
    if kind == "phone":
        digits = re.sub(r"\D", "", value)
        return digits[-11:] if len(digits) > 11 else digits
    if kind in ("email", "site"):
        return value.strip().lower().removeprefix("https://").removeprefix("http://").rstrip("/")
    return normalize(value)


def guess_contact_kind(value: str) -> str:
    v = value.strip()
    if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
        return "email"
    if re.match(r"(https?://|www\.)", v, re.I):
        return "site"
    if v.startswith("@"):
        return "social"
    if len(re.sub(r"\D", "", v)) >= 8 and re.fullmatch(r"[\d\s()+\-.]+", v):
        return "phone"
    return "other"


class OrgStore:
    def __init__(self, memory_store: MemoryStore) -> None:
        self.mem = memory_store
        self.conn: sqlite3.Connection = memory_store.conn

    def _log(self, table: str, row_id: str, op: str, before: Any, after: Any, actor: str,
             operation_id: str | None = None) -> None:
        self.mem._log(table, row_id, op, before, after, actor, operation_id)

    # ================================================================== setores
    def sectors(self, include_archived: bool = False) -> list[dict[str, Any]]:
        cond = "" if include_archived else " AND s.archived=0"
        rows = self.conn.execute(
            "SELECT s.*, (SELECT COUNT(*) FROM space sp JOIN node n ON n.id=sp.node_id "
            "WHERE sp.sector_id=s.id AND n.deleted_at IS NULL AND sp.archived=0) AS spaces "
            "FROM sector s WHERE s.deleted_at IS NULL" + cond + " ORDER BY s.sort_order, s.name COLLATE NOCASE")
        return [self._sector_row(r) for r in rows]

    @staticmethod
    def _sector_row(r: sqlite3.Row) -> dict[str, Any]:
        d = {k: r[k] for k in ("id", "name", "description", "color", "icon", "sort_order")}
        d["archived"] = bool(r["archived"])
        d["description"] = d["description"] or ""
        if "spaces" in r.keys():
            d["spaces"] = r["spaces"]
        return d

    def sector(self, sector_id: str) -> dict[str, Any]:
        r = self.conn.execute("SELECT * FROM sector WHERE id=? AND deleted_at IS NULL", (sector_id,)).fetchone()
        if r is None:
            raise NotFound(sector_id)
        return self._sector_row(r)

    def find_sector(self, name: str) -> dict[str, Any] | None:
        key = normalize(name)
        best, score = None, 0.0
        for s in self.sectors(include_archived=True):
            sc = name_similarity(key, normalize(s["name"]))
            if sc > score:
                best, score = s, sc
        return best if score >= SAME_SPACE else None

    def create_sector(self, name: str, description: str = "", color: str | None = None, icon: str | None = None,
                      *, actor: str = "user") -> dict[str, Any]:
        name = _clean(name, 80)
        if not name:
            raise ValueError("o nome do setor não pode ficar vazio")
        existing = self.find_sector(name)
        if existing:
            raise DuplicateError({"id": existing["id"], "title": existing["name"], "type": "sector"})
        sid, now = new_id(), utc_now_iso()
        order = (self.conn.execute("SELECT COALESCE(MAX(sort_order), 0) FROM sector").fetchone()[0] or 0) + 10
        with transaction(self.conn):
            self.conn.execute(
                "INSERT INTO sector(id, name, description, color, icon, sort_order, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?)", (sid, name, _clean(description, 400), color, icon, order, now, now))
            self._log("sector", sid, "insert", None, {"name": name}, actor)
        return self.sector(sid)

    def update_sector(self, sector_id: str, values: dict[str, Any], *, actor: str = "user") -> dict[str, Any]:
        before = self.sector(sector_id)
        allowed = {"name", "description", "color", "icon", "sort_order", "archived"}
        sets, args = [], []
        for k, v in values.items():
            if k not in allowed:
                raise ValueError(f"campo desconhecido: {k}")
            if k == "name":
                v = _clean(v, 80)
                if not v:
                    raise ValueError("o nome do setor não pode ficar vazio")
            if k == "archived":
                v = int(bool(v))
            sets.append(f"{k}=?")
            args.append(v)
        if not sets:
            return before
        with transaction(self.conn):
            self.conn.execute(f"UPDATE sector SET {', '.join(sets)}, updated_at=? WHERE id=?",
                              (*args, utc_now_iso(), sector_id))
            self._log("sector", sector_id, "update", {k: before.get(k) for k in values}, values, actor)
        return self.sector(sector_id)

    def delete_sector(self, sector_id: str, *, actor: str = "user") -> dict[str, Any]:
        """Exclui o setor; os espaços ficam sem setor (nada é apagado junto). Devolve dados para desfazer."""
        self.sector(sector_id)
        spaces = [r[0] for r in self.conn.execute("SELECT node_id FROM space WHERE sector_id=?", (sector_id,))]
        with transaction(self.conn):
            self.conn.execute("UPDATE space SET sector_id=NULL WHERE sector_id=?", (sector_id,))
            self.conn.execute("UPDATE sector SET deleted_at=? WHERE id=?", (utc_now_iso(), sector_id))
            self._log("sector", sector_id, "delete", None, {"spaces": spaces}, actor)
        return {"sector_id": sector_id, "spaces": spaces}

    def restore_sector(self, payload: dict[str, Any]) -> None:
        with transaction(self.conn):
            self.conn.execute("UPDATE sector SET deleted_at=NULL WHERE id=?", (payload["sector_id"],))
            for sp in payload["spaces"]:
                self.conn.execute("UPDATE space SET sector_id=? WHERE node_id=?", (payload["sector_id"], sp))

    def reorder_sectors(self, ids: list[str]) -> None:
        with transaction(self.conn):
            for i, sid in enumerate(ids):
                self.conn.execute("UPDATE sector SET sort_order=? WHERE id=?", ((i + 1) * 10, sid))

    # ================================================================== espaços
    def _space_base(self) -> str:
        return ("SELECT n.id, n.title, n.summary, n.created_at, n.updated_at, n.created_by, sp.sector_id, sp.kind, "
                "sp.parent_space_id, sp.entity_id, sp.notes, sp.color, sp.sort_order, sp.archived, "
                "s.name AS sector_name, e.title AS entity_title, e.type AS entity_type "
                "FROM space sp JOIN node n ON n.id=sp.node_id AND n.deleted_at IS NULL "
                "LEFT JOIN sector s ON s.id=sp.sector_id AND s.deleted_at IS NULL "
                "LEFT JOIN node e ON e.id=sp.entity_id AND e.deleted_at IS NULL ")

    @staticmethod
    def _space_row(r: sqlite3.Row) -> dict[str, Any]:
        return {"id": r["id"], "title": r["title"], "description": r["summary"] or "", "sector_id": r["sector_id"],
                "sector_name": r["sector_name"] or "", "kind": r["kind"],
                "kind_label": SPACE_KIND_LABELS.get(r["kind"], r["kind"]), "parent_space_id": r["parent_space_id"],
                "entity_id": r["entity_id"] if r["entity_title"] is not None else None,
                "entity_title": r["entity_title"] or "", "entity_type": r["entity_type"] or "",
                "notes": r["notes"] or "", "color": r["color"], "sort_order": r["sort_order"],
                "archived": bool(r["archived"]), "created_at": r["created_at"], "updated_at": r["updated_at"],
                "created_by": r["created_by"]}

    def space(self, space_id: str) -> dict[str, Any]:
        r = self.conn.execute(self._space_base() + "WHERE n.id=?", (space_id,)).fetchone()
        if r is None:
            raise NotFound(space_id)
        return self._space_row(r)

    def spaces(self, sector_id: str | None = None, include_archived: bool = False,
               query: str = "") -> list[dict[str, Any]]:
        conds, args = [], []
        if sector_id == "":
            conds.append("sp.sector_id IS NULL")
        elif sector_id:
            conds.append("sp.sector_id=?")
            args.append(sector_id)
        if not include_archived:
            conds.append("sp.archived=0")
        sql = self._space_base() + (("WHERE " + " AND ".join(conds)) if conds else "")
        out = [self._space_row(r) for r in self.conn.execute(sql + " ORDER BY sp.sort_order, n.title COLLATE NOCASE",
                                                              args)]
        if query:
            q = normalize(query)
            out = [s for s in out if q in normalize(s["title"]) or q in normalize(s["entity_title"])]
        for s in out:
            s.update(self.space_counts(s["id"]))
        return out

    def space_counts(self, space_id: str) -> dict[str, int]:
        members = self.conn.execute(
            "SELECT COUNT(*) FROM edge e JOIN node n ON n.id=e.src_id AND n.deleted_at IS NULL "
            "WHERE e.dst_id=? AND e.rel_type='in_space' AND e.deleted_at IS NULL AND n.type IN "
            "('person','organization')", (space_id,)).fetchone()[0]
        projects = len(self.space_projects(space_id))
        convs = self.conn.execute("SELECT COUNT(*) FROM node WHERE space_id=? AND type='conversation' "
                                  "AND deleted_at IS NULL", (space_id,)).fetchone()[0]
        mems = self.conn.execute(
            "SELECT COUNT(*) FROM node n JOIN memory_item m ON m.node_id=n.id WHERE n.space_id=? "
            "AND n.deleted_at IS NULL AND m.status='active'", (space_id,)).fetchone()[0]
        return {"people": members, "projects": projects, "conversations": convs, "memories": mems}

    def find_space(self, name: str, entity_id: str | None = None) -> tuple[dict[str, Any] | None, list[dict]]:
        """Espaço igual (mesmo nome ou mesma entidade) e espaços parecidos (para perguntar antes de criar)."""
        key = normalize(name)
        same, similar = None, []
        for s in self.spaces(include_archived=True):
            if entity_id and s["entity_id"] == entity_id:
                return s, []
            score = max(name_similarity(key, normalize(s["title"])),
                        name_similarity(key, normalize(s["entity_title"])) if s["entity_title"] else 0.0)
            if score >= SAME_SPACE:
                same = same or s
            elif score >= SIMILAR_SPACE:
                similar.append(s)
        return same, similar

    def create_space(self, title: str, *, sector_id: str | None = None, kind: str = "other", description: str = "",
                     entity_id: str | None = None, parent_space_id: str | None = None, actor: str = "user",
                     allow_similar: bool = True, operation_id: str | None = None) -> dict[str, Any]:
        title = _clean(title, 120)
        if not title:
            raise ValueError("o nome do espaço não pode ficar vazio")
        if kind not in SPACE_KINDS:
            raise ValueError(f"tipo de espaço inválido: {kind}")
        if sector_id:
            self.sector(sector_id)
        if entity_id:
            self.mem.node(entity_id)
        same, similar = self.find_space(title, entity_id)
        if same:
            raise DuplicateError(same)
        if similar and not allow_similar:
            raise DuplicateError(similar[0], similar=True)
        with transaction(self.conn):
            node = self.mem.create_entity("space", title, _clean(description, 1000) or None, actor=actor,
                                          operation_id=operation_id)
            order = (self.conn.execute("SELECT COALESCE(MAX(sort_order), 0) FROM space").fetchone()[0] or 0) + 10
            self.conn.execute(
                "INSERT INTO space(node_id, sector_id, kind, parent_space_id, entity_id, sort_order) "
                "VALUES (?,?,?,?,?,?)", (node["id"], sector_id, kind, parent_space_id, entity_id, order))
            if entity_id:
                self.mem.add_edge(node["id"], entity_id, "space_of", actor=actor)
                self.conn.execute("UPDATE space_suggestion SET status='accepted', resolved_at=? "
                                  "WHERE entity_id=? AND status='open'", (utc_now_iso(), entity_id))
            self._log("space", node["id"], "insert", None,
                      {"sector_id": sector_id, "kind": kind, "entity_id": entity_id}, actor, operation_id)
        return self.space(node["id"])

    def update_space(self, space_id: str, values: dict[str, Any], *, actor: str = "user") -> dict[str, Any]:
        before = self.space(space_id)
        node_changes: dict[str, Any] = {}
        row_sets, row_args = [], []
        for k, v in values.items():
            if k == "title":
                node_changes["title"] = _clean(v, 120)
            elif k == "description":
                node_changes["summary"] = _clean(v, 1000)
            elif k in ("sector_id", "kind", "notes", "color", "archived", "parent_space_id", "sort_order"):
                if k == "kind" and v not in SPACE_KINDS:
                    raise ValueError(f"tipo de espaço inválido: {v}")
                if k == "sector_id" and v:
                    self.sector(v)
                if k == "parent_space_id" and v == space_id:
                    raise ValueError("um espaço não pode estar dentro dele mesmo")
                if k == "archived":
                    v = int(bool(v))
                if k == "notes":
                    v = str(v or "")[:20000]
                row_sets.append(f"{k}=?")
                row_args.append(v or (0 if k in ("archived", "sort_order") else None) if k != "notes" else v)
            elif k == "entity_id":
                self._set_space_entity(space_id, before["entity_id"], v or None, actor)
            else:
                raise ValueError(f"campo desconhecido: {k}")
        with transaction(self.conn):
            if node_changes:
                if "title" in node_changes and not node_changes["title"]:
                    raise ValueError("o nome do espaço não pode ficar vazio")
                self.mem.update_node(space_id, node_changes, actor=actor)
            if row_sets:
                self.conn.execute(f"UPDATE space SET {', '.join(row_sets)} WHERE node_id=?", (*row_args, space_id))
                self.conn.execute("UPDATE node SET updated_at=? WHERE id=?", (utc_now_iso(), space_id))
                self._log("space", space_id, "update",
                          {k: before.get(k) for k in values if k in before}, values, actor)
        return self.space(space_id)

    def _set_space_entity(self, space_id: str, old: str | None, new: str | None, actor: str) -> None:
        if old == new:
            return
        with transaction(self.conn):
            if old:
                for e in self.conn.execute("SELECT id FROM edge WHERE src_id=? AND dst_id=? AND rel_type='space_of' "
                                           "AND deleted_at IS NULL", (space_id, old)).fetchall():
                    self.mem.delete_edge(e[0], actor=actor)
            if new:
                self.mem.node(new)
                self.mem.add_edge(space_id, new, "space_of", actor=actor)
            self.conn.execute("UPDATE space SET entity_id=? WHERE node_id=?", (new, space_id))

    def add_to_space(self, space_id: str, node_id: str, *, actor: str = "user") -> dict[str, Any]:
        self.space(space_id)
        n = self.mem.node(node_id)
        if n["type"] in ("person", "organization", "project", "place", "topic"):
            return self.mem.add_edge(node_id, space_id, "in_space", actor=actor)
        with transaction(self.conn):   # registros próprios (conversa, memória, projeto...) pertencem ao espaço
            self.conn.execute("UPDATE node SET space_id=?, updated_at=? WHERE id=?",
                              (space_id, utc_now_iso(), node_id))
            self._log("node", node_id, "update", {"space_id": n["space_id"]}, {"space_id": space_id}, actor)
        return {"id": node_id, "space_id": space_id}

    def remove_from_space(self, space_id: str, node_id: str, *, actor: str = "user") -> None:
        with transaction(self.conn):
            for e in self.conn.execute("SELECT id FROM edge WHERE src_id=? AND dst_id=? AND rel_type='in_space' "
                                       "AND deleted_at IS NULL", (node_id, space_id)).fetchall():
                self.mem.delete_edge(e[0], actor=actor)
            if self.conn.execute("SELECT 1 FROM node WHERE id=? AND space_id=?", (node_id, space_id)).fetchone():
                self.conn.execute("UPDATE node SET space_id=NULL, updated_at=? WHERE id=?", (utc_now_iso(), node_id))
                self._log("node", node_id, "update", {"space_id": space_id}, {"space_id": None}, actor)

    def scope_ids(self, space_id: str) -> set[str]:
        """O que pertence ao espaço: ele mesmo, a entidade que ele representa, os membros, os registros
        próprios (projetos, conversas, memórias), espaços filhos e o que está ligado diretamente à entidade."""
        ids: set[str] = set()
        todo = [space_id]
        while todo:
            sid = todo.pop()
            if sid in ids:
                continue
            ids.add(sid)
            sp = self.conn.execute("SELECT entity_id FROM space WHERE node_id=?", (sid,)).fetchone()
            anchors = {sid}
            if sp and sp["entity_id"]:
                anchors.add(sp["entity_id"])
            for r in self.conn.execute(
                    "SELECT e.src_id FROM edge e JOIN node n ON n.id=e.src_id AND n.deleted_at IS NULL "
                    "WHERE e.dst_id=? AND e.rel_type='in_space' AND e.deleted_at IS NULL", (sid,)):
                anchors.add(r[0])
            for r in self.conn.execute("SELECT id FROM node WHERE space_id=? AND deleted_at IS NULL", (sid,)):
                anchors.add(r[0])
            ids |= anchors
            # vizinhos diretos da entidade e dos projetos do espaço (ex.: pessoas que trabalham no cliente)
            core = [a for a in anchors if a != sid]
            for i in range(0, len(core), 400):
                chunk = core[i:i + 400]
                qs = ",".join("?" * len(chunk))
                for r in self.conn.execute(
                        f"SELECT e.src_id, e.dst_id FROM edge e JOIN rel_type t ON t.code=e.rel_type "
                        f"WHERE e.deleted_at IS NULL AND e.rel_type NOT IN ('mentions','mentioned_in','about',"
                        f"'subject_of','derived_from','source_of','in_space','space_includes','space_of','has_space') "
                        f"AND (e.src_id IN ({qs}) OR e.dst_id IN ({qs}))", (*chunk, *chunk)):
                    ids.add(r[0])
                    ids.add(r[1])
            todo += [r[0] for r in self.conn.execute(
                "SELECT sp.node_id FROM space sp JOIN node n ON n.id=sp.node_id AND n.deleted_at IS NULL "
                "WHERE sp.parent_space_id=?", (sid,))]
        # nós de outros espaços não entram por vizinhança
        foreign = {r[0] for r in self.conn.execute(
            "SELECT id FROM node WHERE type='space' AND deleted_at IS NULL")} - {s for s in ids
                                                                             if self._is_space(s)}
        return ids - foreign

    def _is_space(self, node_id: str) -> bool:
        return self.conn.execute("SELECT 1 FROM space WHERE node_id=?", (node_id,)).fetchone() is not None

    def space_members(self, space_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT n.id, n.type, n.title, n.summary, e.id AS edge_id, e.created_by FROM edge e "
            "JOIN node n ON n.id=e.src_id AND n.deleted_at IS NULL WHERE e.dst_id=? AND e.rel_type='in_space' "
            "AND e.deleted_at IS NULL ORDER BY n.title COLLATE NOCASE", (space_id,))
        return [{"id": r["id"], "type": r["type"], "type_label": TYPE_LABELS.get(r["type"], r["type"]),
                 "title": r["title"], "summary": r["summary"] or "", "edge_id": r["edge_id"],
                 "created_by": r["created_by"]} for r in rows]

    def space_projects(self, space_id: str) -> list[str]:
        sp = self.conn.execute("SELECT entity_id FROM space WHERE node_id=?", (space_id,)).fetchone()
        ent = sp["entity_id"] if sp else None
        rows = self.conn.execute(
            "SELECT DISTINCT n.id FROM node n JOIN project p ON p.node_id=n.id WHERE n.deleted_at IS NULL AND ("
            "n.space_id=? OR n.id=? OR p.client_org_id=? OR n.id IN (SELECT src_id FROM edge WHERE dst_id=? "
            "AND rel_type='in_space' AND deleted_at IS NULL))", (space_id, ent, ent, space_id))
        return [r[0] for r in rows]

    # ------------------------------------------------------------------ sugestões de espaço
    def suggest_space(self, entity_id: str, kind: str, reason: str) -> bool:
        node = self.mem.node(entity_id)
        same, _ = self.find_space(node["title"], entity_id)
        if same:
            return False
        cur = self.conn.execute("INSERT OR IGNORE INTO space_suggestion(id, entity_id, kind, reason, created_at) "
                                "VALUES (?,?,?,?,?)", (new_id(), entity_id, kind, reason, utc_now_iso()))
        return cur.rowcount > 0

    def space_suggestions(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT s.id, s.entity_id, s.kind, s.reason, n.title, n.type FROM space_suggestion s "
            "JOIN node n ON n.id=s.entity_id AND n.deleted_at IS NULL WHERE s.status='open' "
            "AND NOT EXISTS (SELECT 1 FROM space sp JOIN node x ON x.id=sp.node_id AND x.deleted_at IS NULL "
            "WHERE sp.entity_id=s.entity_id) ORDER BY s.created_at DESC")
        return [{"id": r["id"], "entity_id": r["entity_id"], "kind": r["kind"],
                 "kind_label": SPACE_KIND_LABELS.get(r["kind"], r["kind"]), "reason": r["reason"] or "",
                 "title": r["title"], "type": r["type"]} for r in rows]

    def resolve_space_suggestion(self, sid: str, status: str) -> dict[str, Any]:
        r = self.conn.execute("SELECT * FROM space_suggestion WHERE id=?", (sid,)).fetchone()
        if r is None:
            raise NotFound(sid)
        with transaction(self.conn):
            self.conn.execute("UPDATE space_suggestion SET status=?, resolved_at=? WHERE id=?",
                              (status, utc_now_iso(), sid))
        return dict(r)

    # ================================================================== pessoas e empresas
    def _entity_extra(self, node: dict[str, Any]) -> dict[str, Any]:
        if node["type"] == "person":
            r = self.conn.execute("SELECT * FROM person WHERE node_id=?", (node["id"],)).fetchone()
            return {"given_name": r["given_name"] or "", "family_name": r["family_name"] or "",
                    "category": r["category"] or "", "notes": r["notes"] or "", "is_client": False} if r else {}
        if node["type"] == "organization":
            r = self.conn.execute("SELECT * FROM organization WHERE node_id=?", (node["id"],)).fetchone()
            return {"legal_name": r["legal_name"] or "", "trade_name": r["trade_name"] or "",
                    "category": r["category"] or "", "notes": r["notes"] or "",
                    "is_client": bool(r["is_client"])} if r else {}
        return {}

    def contacts_list(self, *, types: list[str] | None = None, query: str = "", category: str = "",
                      clients_only: bool = False, space_id: str | None = None,
                      limit: int = 500) -> list[dict[str, Any]]:
        types = [t for t in (types or list(CONTACT_TYPES)) if t in CONTACT_TYPES] or list(CONTACT_TYPES)
        qs = ",".join("?" * len(types))
        sql = ("SELECT n.id, n.type, n.title, n.summary, n.updated_at, "
               "COALESCE(p.category, o.category, '') AS category, "
               f"COALESCE(o.is_client, 0) AS is_client FROM node n LEFT JOIN person p ON p.node_id=n.id "
               f"LEFT JOIN organization o ON o.node_id=n.id WHERE n.deleted_at IS NULL AND n.type IN ({qs})")
        args: list[Any] = list(types)
        if clients_only:
            sql += " AND o.is_client=1"
        if category:
            sql += " AND COALESCE(p.category, o.category, '')=?"
            args.append(category)
        if space_id:
            ids = self.scope_ids(space_id)
            if not ids:
                return []
            sql += f" AND n.id IN ({','.join('?' * len(ids))})"
            args += list(ids)
        if query:
            q = normalize(query)
            hits = {r[0] for r in self.conn.execute(
                "SELECT node_id FROM alias WHERE alias_normalized LIKE ?", (f"%{q}%",))}
            sql += f" AND (n.id IN ({','.join('?' * len(hits))}) OR n.title LIKE ?)" if hits else " AND n.title LIKE ?"
            args += [*hits, f"%{query.strip()}%"]
        sql += " ORDER BY n.title COLLATE NOCASE LIMIT ?"
        args.append(limit)
        rows = self.conn.execute(sql, args).fetchall()
        prim = self._primary_contacts([r["id"] for r in rows])
        return [{"id": r["id"], "type": r["type"], "type_label": TYPE_LABELS.get(r["type"], r["type"]),
                 "title": r["title"], "summary": r["summary"] or "", "category": r["category"] or "",
                 "is_client": bool(r["is_client"]), "phone": prim.get((r["id"], "phone"), ""),
                 "email": prim.get((r["id"], "email"), ""), "updated_at": r["updated_at"]} for r in rows]

    def _primary_contacts(self, ids: list[str]) -> dict[tuple[str, str], str]:
        out: dict[tuple[str, str], str] = {}
        for i in range(0, len(ids), 400):
            chunk = ids[i:i + 400]
            for r in self.conn.execute(
                    f"SELECT owner_id, kind, value FROM contact_point WHERE deleted_at IS NULL AND kind IN "
                    f"('phone','email') AND owner_id IN ({','.join('?' * len(chunk))}) "
                    f"ORDER BY is_primary DESC, created_at", chunk):
                out.setdefault((r["owner_id"], r["kind"]), r["value"])
        return out

    def categories(self) -> list[str]:
        rows = self.conn.execute(
            "SELECT category FROM person WHERE category IS NOT NULL AND category<>'' UNION "
            "SELECT category FROM organization WHERE category IS NOT NULL AND category<>'' ORDER BY 1")
        return [r[0] for r in rows]

    def create_contact_entity(self, type_: str, title: str, *, summary: str = "", category: str = "",
                              is_client: bool = False, notes: str = "", contacts: list[dict] | None = None,
                              aliases: list[str] | None = None, actor: str = "user",
                              operation_id: str | None = None) -> dict[str, Any]:
        if type_ not in CONTACT_TYPES:
            raise ValueError("tipo inválido (pessoa ou empresa)")
        with transaction(self.conn):
            node = self.mem.create_entity(type_, title, _clean(summary, 1000) or None, actor=actor,
                                          aliases=aliases, operation_id=operation_id)
            extra = {"category": _clean(category, 60) or None, "notes": str(notes or "")[:20000]}
            if type_ == "organization":
                extra["is_client"] = int(bool(is_client))
            self._update_typed(node["id"], type_, extra)
            for c in contacts or []:
                self.add_contact_point(node["id"], c.get("kind") or guess_contact_kind(c.get("value", "")),
                                       c.get("value", ""), c.get("label") or None, actor=actor)
        return self.contact_detail_basic(node["id"])

    def _update_typed(self, node_id: str, type_: str, values: dict[str, Any]) -> None:
        table = "person" if type_ == "person" else "organization"
        if not values:
            return
        cols = ", ".join(f"{k}=?" for k in values)
        self.conn.execute(f"INSERT OR IGNORE INTO {table}(node_id) VALUES (?)", (node_id,))
        self.conn.execute(f"UPDATE {table} SET {cols} WHERE node_id=?", (*values.values(), node_id))

    def update_contact_entity(self, node_id: str, values: dict[str, Any], *, actor: str = "user",
                              operation_id: str | None = None) -> dict[str, Any]:
        node = self.mem.node(node_id)
        if node["type"] not in CONTACT_TYPES:
            raise ValueError("não é uma pessoa ou empresa")
        before = {**self._entity_extra(node), "title": node["title"], "summary": node["summary"]}
        node_changes = {k if k != "description" else "summary": v for k, v in values.items()
                        if k in ("title", "summary", "description")}
        typed_allowed = {"person": {"given_name", "family_name", "category", "notes"},
                         "organization": {"legal_name", "trade_name", "category", "notes", "is_client"}}[node["type"]]
        typed: dict[str, Any] = {}
        for k, v in values.items():
            if k in ("title", "summary", "description"):
                continue
            if k not in typed_allowed:
                raise ValueError(f"campo desconhecido: {k}")
            if actor == "ai" and k in node["locked_fields"]:
                raise LockedError(k)
            typed[k] = int(bool(v)) if k == "is_client" else (str(v or "")[:20000] if k == "notes"
                                                              else _clean(v, 120) or None)
        with transaction(self.conn):
            if node_changes:
                self.mem.update_node(node_id, node_changes, actor=actor, operation_id=operation_id)
            if typed:
                self._update_typed(node_id, node["type"], typed)
                if actor == "user":
                    locked = sorted(set(node["locked_fields"]) | (set(typed) - {"notes"}))
                    self.conn.execute("UPDATE node SET locked_fields=?, updated_at=?, updated_by=? WHERE id=?",
                                      (orjson.dumps(locked).decode(), utc_now_iso(), actor, node_id))
                self._log(node["type"], node_id, "update", {k: before.get(k) for k in typed}, typed, actor,
                          operation_id)
        return self.contact_detail_basic(node_id)

    def contact_detail_basic(self, node_id: str) -> dict[str, Any]:
        node = self.mem.node(node_id)
        return {**node, **self._entity_extra(node), "contacts": self.contact_points(node_id),
                "fields": self.field_values(node_id)}

    # ------------------------------------------------------------------ contatos (telefone, e-mail...)
    def contact_points(self, owner_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT * FROM contact_point WHERE owner_id=? AND deleted_at IS NULL "
                                 "ORDER BY kind, is_primary DESC, created_at", (owner_id,))
        return [{"id": r["id"], "kind": r["kind"], "kind_label": CONTACT_LABELS.get(r["kind"], r["kind"]),
                 "value": r["value"], "label": r["label"] or "", "is_primary": bool(r["is_primary"]),
                 "created_by": r["created_by"], "locked": bool(r["locked"]), "created_at": r["created_at"]}
                for r in rows]

    def contact_point(self, cp_id: str) -> dict[str, Any]:
        r = self.conn.execute("SELECT * FROM contact_point WHERE id=?", (cp_id,)).fetchone()
        if r is None:
            raise NotFound(cp_id)
        return dict(r)

    def add_contact_point(self, owner_id: str, kind: str, value: str, label: str | None = None, *,
                          primary: bool | None = None, actor: str = "user",
                          operation_id: str | None = None) -> dict[str, Any]:
        """Adiciona um contato. Se já existe o mesmo (telefone com os mesmos dígitos...), devolve o existente.
        Um contato novo do mesmo tipo vira o principal; os anteriores continuam guardados."""
        owner = self.mem.node(owner_id)
        if kind not in CONTACT_KINDS:
            raise ValueError(f"tipo de contato inválido: {kind}")
        value = _clean(value, 300)
        if not value:
            raise ValueError("o contato não pode ficar vazio")
        key = contact_key(kind, value)
        for c in self.contact_points(owner_id):
            if c["kind"] == kind and contact_key(kind, c["value"]) == key:
                return {**c, "new": False}
        cid, now = new_id(), utc_now_iso()
        make_primary = True if primary is None else bool(primary)
        with transaction(self.conn):
            if make_primary:
                self.conn.execute("UPDATE contact_point SET is_primary=0 WHERE owner_id=? AND kind=? "
                                  "AND deleted_at IS NULL", (owner_id, kind))
            self.conn.execute(
                "INSERT INTO contact_point(id, owner_id, kind, value, label, is_primary, created_by, locked, "
                "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (cid, owner_id, kind, value, _clean(label, 60) or None, int(make_primary), actor,
                 int(actor == "user"), now, now))
            self.conn.execute("UPDATE node SET updated_at=? WHERE id=?", (now, owner_id))
            self._log("contact_point", owner_id, "insert", None,
                      {"id": cid, "kind": kind, "value": value, "owner": owner["title"]}, actor, operation_id)
        return {**next(c for c in self.contact_points(owner_id) if c["id"] == cid), "new": True}

    def update_contact_point(self, cp_id: str, values: dict[str, Any], *, actor: str = "user") -> dict[str, Any]:
        cp = self.contact_point(cp_id)
        if actor == "ai" and cp["locked"]:
            raise LockedError("contato")
        sets, args = [], []
        for k, v in values.items():
            if k == "value":
                v = _clean(v, 300)
                if not v:
                    raise ValueError("o contato não pode ficar vazio")
            elif k == "label":
                v = _clean(v, 60) or None
            elif k == "kind":
                if v not in CONTACT_KINDS:
                    raise ValueError(f"tipo de contato inválido: {v}")
            elif k == "is_primary":
                v = int(bool(v))
            else:
                raise ValueError(f"campo desconhecido: {k}")
            sets.append(f"{k}=?")
            args.append(v)
        with transaction(self.conn):
            if values.get("is_primary"):
                self.conn.execute("UPDATE contact_point SET is_primary=0 WHERE owner_id=? AND kind=?",
                                  (cp["owner_id"], values.get("kind", cp["kind"])))
            self.conn.execute(f"UPDATE contact_point SET {', '.join(sets)}, locked=?, updated_at=? WHERE id=?",
                              (*args, int(actor == "user" or bool(cp["locked"])), utc_now_iso(), cp_id))
            self._log("contact_point", cp["owner_id"], "update", {k: cp[k] for k in values}, {"id": cp_id, **values},
                      actor)
        return dict(self.contact_point(cp_id))

    def remove_contact_point(self, cp_id: str, *, actor: str = "user") -> dict[str, Any]:
        cp = self.contact_point(cp_id)
        with transaction(self.conn):
            self.conn.execute("UPDATE contact_point SET deleted_at=? WHERE id=?", (utc_now_iso(), cp_id))
            self._log("contact_point", cp["owner_id"], "delete", {"id": cp_id, "kind": cp["kind"],
                                                                   "value": cp["value"]}, None, actor)
        return {"contact_point_id": cp_id}

    def restore_contact_point(self, cp_id: str) -> None:
        with transaction(self.conn):
            self.conn.execute("UPDATE contact_point SET deleted_at=NULL WHERE id=?", (cp_id,))

    # ------------------------------------------------------------------ campos personalizados
    def field_defs(self, applies_to: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM custom_field_def WHERE deleted_at IS NULL"
        args: list[Any] = []
        if applies_to:
            sql += " AND applies_to_type=?"
            args.append(applies_to)
        rows = self.conn.execute(sql + " ORDER BY sort_order, label COLLATE NOCASE", args)
        return [{"id": r["id"], "applies_to": r["applies_to_type"], "key": r["key"], "label": r["label"],
                 "data_type": r["data_type"], "options": orjson.loads(r["options"]), "sort_order": r["sort_order"]}
                for r in rows]

    def create_field_def(self, applies_to: str, label: str, data_type: str = "text",
                         options: list[str] | None = None, *, actor: str = "user") -> dict[str, Any]:
        if applies_to not in ("person", "organization", "project", "space"):
            raise ValueError("campos personalizados valem para pessoas, empresas, projetos e espaços")
        label = _clean(label, 60)
        if not label:
            raise ValueError("o nome do campo não pode ficar vazio")
        if data_type not in FIELD_TYPES:
            raise ValueError(f"tipo de campo inválido: {data_type}")
        key = normalize(label).replace(" ", "_")
        if self.conn.execute("SELECT 1 FROM custom_field_def WHERE applies_to_type=? AND key=? AND deleted_at IS NULL",
                             (applies_to, key)).fetchone():
            raise ValueError(f"já existe o campo “{label}”")
        fid = new_id()
        opts = [o for o in (_clean(x, 60) for x in options or []) if o]
        if data_type == "choice" and not opts:
            raise ValueError("informe as opções do campo de escolha")
        order = (self.conn.execute("SELECT COALESCE(MAX(sort_order), 0) FROM custom_field_def").fetchone()[0] or 0) + 10
        with transaction(self.conn):
            self.conn.execute(
                "INSERT INTO custom_field_def(id, applies_to_type, key, label, data_type, options, sort_order, "
                "created_at) VALUES (?,?,?,?,?,?,?,?)",
                (fid, applies_to, key, label, data_type, orjson.dumps(opts).decode(), order, utc_now_iso()))
            self._log("custom_field_def", fid, "insert", None, {"label": label, "applies_to": applies_to}, actor)
        return next(f for f in self.field_defs(applies_to) if f["id"] == fid)

    def update_field_def(self, field_id: str, values: dict[str, Any], *, actor: str = "user") -> dict[str, Any]:
        r = self.conn.execute("SELECT * FROM custom_field_def WHERE id=? AND deleted_at IS NULL",
                              (field_id,)).fetchone()
        if r is None:
            raise NotFound(field_id)
        sets, args = [], []
        if "label" in values:
            lbl = _clean(values["label"], 60)
            if not lbl:
                raise ValueError("o nome do campo não pode ficar vazio")
            sets.append("label=?")
            args.append(lbl)
        if "options" in values:
            sets.append("options=?")
            args.append(orjson.dumps([o for o in (_clean(x, 60) for x in values["options"]) if o]).decode())
        if "sort_order" in values:
            sets.append("sort_order=?")
            args.append(int(values["sort_order"]))
        if sets:
            with transaction(self.conn):
                self.conn.execute(f"UPDATE custom_field_def SET {', '.join(sets)} WHERE id=?", (*args, field_id))
                self._log("custom_field_def", field_id, "update", {"label": r["label"]}, values, actor)
        return next(f for f in self.field_defs() if f["id"] == field_id)

    def delete_field_def(self, field_id: str, *, actor: str = "user") -> None:
        """Esconde o campo. Os valores ficam guardados (recriar o campo com o mesmo nome não os traz de volta)."""
        with transaction(self.conn):
            self.conn.execute("UPDATE custom_field_def SET deleted_at=? WHERE id=?", (utc_now_iso(), field_id))
            self._log("custom_field_def", field_id, "delete", None, None, actor)

    def field_values(self, node_id: str) -> list[dict[str, Any]]:
        node = self.conn.execute("SELECT type FROM node WHERE id=?", (node_id,)).fetchone()
        if node is None:
            return []
        vals = {r["field_id"]: orjson.loads(r["value"]) for r in self.conn.execute(
            "SELECT field_id, value FROM custom_field_value WHERE node_id=?", (node_id,))}
        return [{**f, "value": vals.get(f["id"])} for f in self.field_defs(node["type"])]

    def set_field_value(self, node_id: str, field_id: str, value: Any, *, actor: str = "user") -> None:
        f = next((x for x in self.field_defs() if x["id"] == field_id), None)
        if f is None:
            raise NotFound(field_id)
        node = self.mem.node(node_id)
        if node["type"] != f["applies_to"]:
            raise ValueError("esse campo é de outro tipo de cadastro")
        value = self._coerce_field(f, value)
        old = self.conn.execute("SELECT value FROM custom_field_value WHERE node_id=? AND field_id=?",
                                (node_id, field_id)).fetchone()
        with transaction(self.conn):
            if value is None:
                self.conn.execute("DELETE FROM custom_field_value WHERE node_id=? AND field_id=?", (node_id, field_id))
            else:
                self.conn.execute(
                    "INSERT INTO custom_field_value(node_id, field_id, value, updated_by, updated_at) "
                    "VALUES (?,?,?,?,?) "
                    "ON CONFLICT(node_id, field_id) DO UPDATE SET value=excluded.value, "
                    "updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                    (node_id, field_id, orjson.dumps(value).decode(), actor, utc_now_iso()))
            self._log("custom_field_value", node_id, "update",
                      {f["label"]: orjson.loads(old[0]) if old else None}, {f["label"]: value}, actor)

    @staticmethod
    def _coerce_field(f: dict[str, Any], value: Any) -> Any:
        if value in (None, ""):
            return None
        t = f["data_type"]
        if t == "number":
            try:
                n = float(str(value).replace(",", "."))
            except ValueError as exc:
                raise ValueError(f"“{f['label']}” precisa ser um número") from exc
            return int(n) if n.is_integer() else n
        if t == "date":
            return _date(value)
        if t == "bool":
            return value if isinstance(value, bool) else str(value).lower() in ("1", "true", "sim", "s", "yes")
        if t == "choice":
            v = _clean(value, 60)
            if v not in f["options"]:
                raise ValueError(f"opção inválida para “{f['label']}”")
            return v
        return str(value)[:2000]

    # ================================================================== fluxos (status) e projetos
    def workflow(self, applies_to: str = "project") -> dict[str, Any]:
        r = self.conn.execute("SELECT * FROM workflow WHERE applies_to=? ORDER BY is_default DESC LIMIT 1",
                              (applies_to,)).fetchone()
        if r is None:
            raise NotFound(applies_to)
        return {"id": r["id"], "name": r["name"], "applies_to": r["applies_to"], "stages": self.stages(r["id"])}

    def stages(self, workflow_id: str = "wf_project", include_archived: bool = False) -> list[dict[str, Any]]:
        cond = "" if include_archived else " AND archived=0"
        rows = self.conn.execute("SELECT * FROM workflow_stage WHERE workflow_id=?" + cond + " ORDER BY sort_order",
                                 (workflow_id,))
        return [{"id": r["id"], "code": r["code"], "label": r["label"], "color": r["color"] or "#8B9BB4",
                 "sort_order": r["sort_order"], "is_terminal": bool(r["is_terminal"]),
                 "archived": bool(r["archived"])} for r in rows]

    def stage(self, stage_id: str) -> dict[str, Any]:
        r = self.conn.execute("SELECT * FROM workflow_stage WHERE id=?", (stage_id,)).fetchone()
        if r is None:
            raise NotFound(stage_id)
        return {"id": r["id"], "workflow_id": r["workflow_id"], "code": r["code"], "label": r["label"],
                "color": r["color"], "sort_order": r["sort_order"], "is_terminal": bool(r["is_terminal"]),
                "archived": bool(r["archived"])}

    def find_stage(self, text: str, workflow_id: str = "wf_project") -> dict[str, Any] | None:
        key = normalize(text)
        best, score = None, 0.0
        for s in self.stages(workflow_id):
            sc = max(name_similarity(key, normalize(s["label"])), 1.0 if key == s["code"] else 0.0)
            if sc > score:
                best, score = s, sc
        return best if score >= 0.75 else None

    def create_stage(self, label: str, color: str | None = None, *, workflow_id: str = "wf_project",
                     is_terminal: bool = False, actor: str = "user") -> dict[str, Any]:
        label = _clean(label, 40)
        if not label:
            raise ValueError("o nome do status não pode ficar vazio")
        if any(normalize(s["label"]) == normalize(label) for s in self.stages(workflow_id)):
            raise ValueError(f"já existe o status “{label}”")
        sid = new_id()
        order = (self.conn.execute("SELECT COALESCE(MAX(sort_order), 0) FROM workflow_stage WHERE workflow_id=?",
                                   (workflow_id,)).fetchone()[0] or 0) + 10
        code = normalize(label).replace(" ", "_")[:40]
        with transaction(self.conn):
            self.conn.execute(
                "INSERT INTO workflow_stage(id, workflow_id, code, label, color, sort_order, is_terminal) "
                "VALUES (?,?,?,?,?,?,?)", (sid, workflow_id, code, label, color, order, int(is_terminal)))
            self._log("workflow_stage", sid, "insert", None, {"label": label}, actor)
        return self.stage(sid)

    def update_stage(self, stage_id: str, values: dict[str, Any], *, actor: str = "user") -> dict[str, Any]:
        before = self.stage(stage_id)
        sets, args = [], []
        for k, v in values.items():
            if k == "label":
                v = _clean(v, 40)
                if not v:
                    raise ValueError("o nome do status não pode ficar vazio")
            elif k in ("is_terminal",):
                v = int(bool(v))
            elif k not in ("color", "sort_order"):
                raise ValueError(f"campo desconhecido: {k}")
            sets.append(f"{k}=?")
            args.append(v)
        if sets:
            with transaction(self.conn):
                self.conn.execute(f"UPDATE workflow_stage SET {', '.join(sets)} WHERE id=?", (*args, stage_id))
                self._log("workflow_stage", stage_id, "update", {k: before.get(k) for k in values}, values, actor)
        return self.stage(stage_id)

    def reorder_stages(self, ids: list[str]) -> None:
        with transaction(self.conn):
            for i, sid in enumerate(ids):
                self.conn.execute("UPDATE workflow_stage SET sort_order=? WHERE id=?", ((i + 1) * 10, sid))

    def archive_stage(self, stage_id: str, move_to: str, *, actor: str = "user") -> int:
        """Remove um status da lista; os projetos nele vão para `move_to` (nada fica sem status)."""
        st = self.stage(stage_id)
        dest = self.stage(move_to)
        if dest["workflow_id"] != st["workflow_id"] or dest["id"] == stage_id or dest["archived"]:
            raise ValueError("escolha outro status ativo do mesmo fluxo")
        with transaction(self.conn):
            moved = [r[0] for r in self.conn.execute("SELECT node_id FROM project WHERE stage_id=?", (stage_id,))]
            for pid in moved:
                self._set_stage(pid, stage_id, move_to, actor)
            self.conn.execute("UPDATE workflow_stage SET archived=1 WHERE id=?", (stage_id,))
            self._log("workflow_stage", stage_id, "update", {"archived": False}, {"archived": True,
                                                                                  "moved_to": move_to}, actor)
        return len(moved)

    def _set_stage(self, project_id: str, old: str | None, new: str, actor: str,
                   operation_id: str | None = None) -> None:
        self.conn.execute("UPDATE project SET stage_id=? WHERE node_id=?", (new, project_id))
        labels = {r["id"]: r["label"] for r in self.conn.execute(
            "SELECT id, label FROM workflow_stage WHERE id IN (?,?)", (old or "", new))}
        self._log("project", project_id, "update", {"status": labels.get(old or "", "")},
                  {"status": labels.get(new, "")}, actor, operation_id)

    # ------------------------------------------------------------------ projetos
    _PROJECT_SQL = (
        "SELECT n.id, n.title, n.summary, n.space_id, n.created_at, n.updated_at, n.created_by, p.workflow_id, "
        "p.stage_id, p.priority, p.start_date, p.due_date, p.client_org_id, p.sort_order, st.label AS stage_label, "
        "st.color AS stage_color, st.is_terminal, st.sort_order AS stage_order, c.title AS client_title, "
        "sp.title AS space_title FROM project p JOIN node n ON n.id=p.node_id AND n.deleted_at IS NULL "
        "LEFT JOIN workflow_stage st ON st.id=p.stage_id LEFT JOIN node c ON c.id=p.client_org_id "
        "AND c.deleted_at IS NULL LEFT JOIN node sp ON sp.id=n.space_id AND sp.deleted_at IS NULL ")

    def _project_row(self, r: sqlite3.Row) -> dict[str, Any]:
        today = date.today().isoformat()
        overdue = bool(r["due_date"] and r["due_date"] < today and not r["is_terminal"])
        return {"id": r["id"], "title": r["title"], "description": r["summary"] or "", "space_id": r["space_id"],
                "space_title": r["space_title"] or "", "stage_id": r["stage_id"], "stage_label": r["stage_label"] or "",
                "stage_color": r["stage_color"] or "#8B9BB4", "stage_order": r["stage_order"] or 0,
                "is_done": bool(r["is_terminal"]), "priority": r["priority"],
                "priority_label": PRIORITY_LABELS[r["priority"]], "start_date": r["start_date"] or "",
                "due_date": r["due_date"] or "", "overdue": overdue,
                "client_id": r["client_org_id"] if r["client_title"] is not None else None,
                "client_title": r["client_title"] or "", "sort_order": r["sort_order"],
                "created_at": r["created_at"], "updated_at": r["updated_at"], "created_by": r["created_by"],
                "responsibles": self.responsibles(r["id"])}

    def responsibles(self, project_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT n.id, n.title FROM edge e JOIN node n ON n.id=e.src_id AND n.deleted_at IS NULL "
            "WHERE e.dst_id=? AND e.rel_type='responsible_for' AND e.deleted_at IS NULL "
            "ORDER BY e.created_at", (project_id,))
        return [{"id": r["id"], "title": r["title"]} for r in rows]

    def project(self, project_id: str) -> dict[str, Any]:
        r = self.conn.execute(self._PROJECT_SQL + "WHERE n.id=?", (project_id,)).fetchone()
        if r is None:
            raise NotFound(project_id)
        return self._project_row(r)

    def projects(self, *, stage_ids: list[str] | None = None, client_id: str | None = None,
                 space_id: str | None = None, priority: str | None = None, query: str = "",
                 include_done: bool = True, responsible_id: str | None = None, sort: str = "due",
                 limit: int = 1000) -> list[dict[str, Any]]:
        conds, args = [], []
        if stage_ids:
            conds.append(f"p.stage_id IN ({','.join('?' * len(stage_ids))})")
            args += stage_ids
        if client_id:
            conds.append("(p.client_org_id=? OR n.id IN (SELECT dst_id FROM edge WHERE src_id=? AND deleted_at IS NULL "
                         "AND rel_type IN ('client_of','owns')) OR n.id IN (SELECT src_id FROM edge WHERE dst_id=? "
                         "AND deleted_at IS NULL AND rel_type IN ('part_of','owned_by')))")
            args += [client_id, client_id, client_id]
        if space_id:
            ids = self.space_projects(space_id)
            conds.append(f"n.id IN ({','.join('?' * len(ids))})" if ids else "0")
            args += ids
        if priority:
            conds.append("p.priority=?")
            args.append(priority)
        if not include_done:
            conds.append("COALESCE(st.is_terminal, 0)=0")
        if responsible_id:
            conds.append("n.id IN (SELECT dst_id FROM edge WHERE src_id=? AND rel_type='responsible_for' "
                         "AND deleted_at IS NULL)")
            args.append(responsible_id)
        if query:
            conds.append("(n.title LIKE ? OR n.summary LIKE ? OR c.title LIKE ?)")
            args += [f"%{query.strip()}%"] * 3
        sql = self._PROJECT_SQL + (("WHERE " + " AND ".join(conds)) if conds else "") + " LIMIT ?"
        rows = [self._project_row(r) for r in self.conn.execute(sql, (*args, limit))]
        keys = {
            "due": lambda p: (p["is_done"], p["due_date"] or "9999", PRIORITY_RANK[p["priority"]], p["title"].lower()),
            "priority": lambda p: (p["is_done"], PRIORITY_RANK[p["priority"]], p["due_date"] or "9999"),
            "name": lambda p: p["title"].lower(),
            "updated": lambda p: p["updated_at"],
            "start": lambda p: (p["start_date"] or "9999", p["title"].lower()),
            "status": lambda p: (p["stage_order"], p["sort_order"], p["title"].lower()),
        }
        rows.sort(key=keys.get(sort, keys["due"]), reverse=sort == "updated")
        return rows

    def find_project(self, name: str) -> dict[str, Any] | None:
        found = self.mem.find_by_alias(name, ("project",)) or self.mem.candidates(name, ("project",), limit=1)
        if found and name_similarity(normalize(name), normalize(found[0]["title"])) >= 0.75:
            return self.project(found[0]["id"])
        if found and self.mem.find_by_alias(name, ("project",)):
            return self.project(found[0]["id"])
        return None

    def create_project(self, title: str, *, description: str = "", client_id: str | None = None,
                       space_id: str | None = None, stage_id: str | None = None, priority: str = "normal",
                       start_date: str | None = None, due_date: str | None = None,
                       responsible_ids: list[str] | None = None, actor: str = "user",
                       operation_id: str | None = None) -> dict[str, Any]:
        if priority not in PRIORITIES:
            raise ValueError(f"prioridade inválida: {priority}")
        start, due = _date(start_date), _date(due_date)
        if start and due and due < start:
            raise ValueError("o prazo não pode ser antes da data de início")
        if client_id and self.mem.node(client_id)["type"] not in ("organization", "person"):
            raise ValueError("o cliente precisa ser uma empresa ou pessoa")
        if space_id:
            self.space(space_id)
        with transaction(self.conn):
            node = self.mem.create_entity("project", title, _clean(description, 4000) or None, actor=actor,
                                          space_id=space_id, operation_id=operation_id)
            pid = node["id"]
            wf = self.workflow("project")
            stage = stage_id or wf["stages"][0]["id"]
            if self.stage(stage)["workflow_id"] != wf["id"]:
                raise ValueError("status inválido para projetos")
            self.conn.execute("UPDATE project SET workflow_id=?, stage_id=?, priority=?, start_date=?, due_date=?, "
                              "client_org_id=? WHERE node_id=?",
                              (wf["id"], stage, priority, start, due, client_id, pid))
            if client_id:
                self.mem.add_edge(client_id, pid, "has_part", actor=actor)
            for rid in responsible_ids or []:
                self.mem.add_edge(rid, pid, "responsible_for", actor=actor)
            self._log("project", pid, "insert", None,
                      {"status": self.stage(stage)["label"], "priority": priority, "due_date": due,
                       "client_id": client_id}, actor, operation_id)
        return self.project(pid)

    def update_project(self, project_id: str, values: dict[str, Any], *, actor: str = "user",
                       operation_id: str | None = None) -> dict[str, Any]:
        before = self.project(project_id)
        node_changes: dict[str, Any] = {}
        row: dict[str, Any] = {}
        for k, v in values.items():
            if k == "title":
                node_changes["title"] = _clean(v, 200)
            elif k == "description":
                node_changes["summary"] = str(v or "")[:4000]
            elif k == "priority":
                if v not in PRIORITIES:
                    raise ValueError(f"prioridade inválida: {v}")
                row["priority"] = v
            elif k in ("start_date", "due_date"):
                row[k] = _date(v)
            elif k == "stage_id":
                if self.stage(v)["workflow_id"] != self.workflow("project")["id"]:
                    raise ValueError("status inválido para projetos")
            elif k == "client_id":
                if v and self.mem.node(v)["type"] not in ("organization", "person"):
                    raise ValueError("o cliente precisa ser uma empresa ou pessoa")
            elif k == "space_id":
                if v:
                    self.space(v)
            elif k == "sort_order":
                row["sort_order"] = int(v)
            elif k == "responsible_ids":
                pass
            else:
                raise ValueError(f"campo desconhecido: {k}")
        start = row.get("start_date", before["start_date"] or None)
        due = row.get("due_date", before["due_date"] or None)
        if start and due and due < start:
            raise ValueError("o prazo não pode ser antes da data de início")
        with transaction(self.conn):
            if node_changes:
                if "title" in node_changes and not node_changes["title"]:
                    raise ValueError("o nome do projeto não pode ficar vazio")
                self.mem.update_node(project_id, node_changes, actor=actor, operation_id=operation_id)
            if row:
                self.conn.execute(f"UPDATE project SET {', '.join(f'{k}=?' for k in row)} WHERE node_id=?",
                                  (*row.values(), project_id))
                self._log("project", project_id, "update", {k: before.get(k) for k in row}, row, actor, operation_id)
            if "stage_id" in values and values["stage_id"] != before["stage_id"]:
                self._set_stage(project_id, before["stage_id"], values["stage_id"], actor, operation_id)
            if "client_id" in values and (values["client_id"] or None) != before["client_id"]:
                new = values["client_id"] or None
                if before["client_id"]:
                    for e in self.conn.execute("SELECT id FROM edge WHERE src_id=? AND dst_id=? "
                                               "AND rel_type='has_part' AND deleted_at IS NULL",
                                               (before["client_id"], project_id)).fetchall():
                        self.mem.delete_edge(e[0], actor=actor)
                if new:
                    self.mem.add_edge(new, project_id, "has_part", actor=actor)
                self.conn.execute("UPDATE project SET client_org_id=? WHERE node_id=?", (new, project_id))
                self._log("project", project_id, "update", {"client_id": before["client_id"]}, {"client_id": new},
                          actor, operation_id)
            if "space_id" in values and (values["space_id"] or None) != before["space_id"]:
                self.conn.execute("UPDATE node SET space_id=? WHERE id=?", (values["space_id"] or None, project_id))
                self._log("project", project_id, "update", {"space_id": before["space_id"]},
                          {"space_id": values["space_id"] or None}, actor, operation_id)
            if "responsible_ids" in values:
                self.set_responsibles(project_id, list(values["responsible_ids"] or []), actor=actor)
            self.conn.execute("UPDATE node SET updated_at=?, updated_by=? WHERE id=?",
                              (utc_now_iso(), actor, project_id))
        return self.project(project_id)

    def set_responsibles(self, project_id: str, person_ids: list[str], *, actor: str = "user") -> None:
        current = {r["id"] for r in self.responsibles(project_id)}
        wanted = set(person_ids)
        with transaction(self.conn):
            for pid in wanted - current:
                if self.mem.node(pid)["type"] != "person":
                    raise ValueError("responsáveis precisam ser pessoas")
                self.mem.add_edge(pid, project_id, "responsible_for", actor=actor)
            for pid in current - wanted:
                for e in self.conn.execute("SELECT id FROM edge WHERE src_id=? AND dst_id=? AND rel_type="
                                           "'responsible_for' AND deleted_at IS NULL", (pid, project_id)).fetchall():
                    self.mem.delete_edge(e[0], actor=actor)

    def projects_of(self, node_id: str) -> list[dict[str, Any]]:
        """Projetos ligados a uma pessoa ou empresa (cliente, responsável, participante ou outra relação)."""
        ids = {r[0] for r in self.conn.execute(
            "SELECT e.dst_id FROM edge e JOIN node n ON n.id=e.dst_id WHERE e.src_id=? AND n.type='project' "
            "AND e.deleted_at IS NULL UNION SELECT e.src_id FROM edge e JOIN node n ON n.id=e.src_id "
            "WHERE e.dst_id=? AND n.type='project' AND e.deleted_at IS NULL AND e.rel_type NOT IN ('mentions')",
            (node_id, node_id))}
        ids |= {r[0] for r in self.conn.execute("SELECT node_id FROM project WHERE client_org_id=?", (node_id,))}
        out = []
        for pid in ids:
            try:
                out.append(self.project(pid))
            except NotFound:
                continue
        return sorted(out, key=lambda p: (p["is_done"], p["due_date"] or "9999"))

    def spaces_of(self, node_id: str) -> list[dict[str, Any]]:
        ids = {r[0] for r in self.conn.execute(
            "SELECT dst_id FROM edge WHERE src_id=? AND rel_type='in_space' AND deleted_at IS NULL", (node_id,))}
        ids |= {r[0] for r in self.conn.execute("SELECT node_id FROM space WHERE entity_id=?", (node_id,))}
        n = self.conn.execute("SELECT space_id FROM node WHERE id=?", (node_id,)).fetchone()
        if n and n[0]:
            ids.add(n[0])
        out = []
        for sid in ids:
            try:
                out.append(self.space(sid))
            except NotFound:
                continue
        return sorted(out, key=lambda s: s["title"].lower())

    def stats(self) -> dict[str, int]:
        q = self.conn.execute
        return {
            "sectors": q("SELECT COUNT(*) FROM sector WHERE deleted_at IS NULL AND archived=0").fetchone()[0],
            "spaces": q("SELECT COUNT(*) FROM space sp JOIN node n ON n.id=sp.node_id AND n.deleted_at IS NULL "
                        "WHERE sp.archived=0").fetchone()[0],
            "people": q("SELECT COUNT(*) FROM node WHERE type='person' AND deleted_at IS NULL").fetchone()[0],
            "organizations": q("SELECT COUNT(*) FROM node WHERE type='organization' "
                               "AND deleted_at IS NULL").fetchone()[0],
            "clients": q("SELECT COUNT(*) FROM organization o JOIN node n ON n.id=o.node_id AND n.deleted_at IS NULL "
                         "WHERE o.is_client=1").fetchone()[0],
            "projects_active": q("SELECT COUNT(*) FROM project p "
                                 "JOIN node n ON n.id=p.node_id AND n.deleted_at IS NULL "
                                 "LEFT JOIN workflow_stage s ON s.id=p.stage_id WHERE COALESCE(s.is_terminal,0)=0"
                                 ).fetchone()[0],
            "suggestions": len(self.space_suggestions()),
        }
