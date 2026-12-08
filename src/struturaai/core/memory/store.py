"""Banco de entidades, fatos, relações e apelidos (grafo de conhecimento no SQLite).

Regras:
- Toda escrita fica no change_log (antes/depois), com o autor (user | ai).
- Campo corrigido pelo usuário entra em `locked_fields`: a IA não consegue mais alterá-lo
  (LockedError). Fatos confirmados pelo usuário ficam `verified`.
- Exclusões são lógicas e podem ser desfeitas.
"""

from __future__ import annotations

import sqlite3
from typing import Any

import orjson

from struturaai.core.db.connection import transaction
from struturaai.core.memory.text import fts_query, normalize, short_title
from struturaai.shared.ids import new_id
from struturaai.shared.timeutil import utc_now_iso

ENTITY_TYPES = ("person", "organization", "project", "place", "topic")
# referências a pessoas e empresas em tabelas das outras fases (tabela, coluna, chave); a mesclagem as move
_ENTITY_REFS = (("project", "client_org_id", "node_id"), ("content_item", "client_org_id", "node_id"),
                ("content_item", "owner_person_id", "node_id"), ("contact_point", "owner_id", "id"),
                ("space", "entity_id", "node_id"))
TYPE_LABELS = {
    "person": "Pessoa", "organization": "Empresa", "project": "Projeto", "place": "Local", "topic": "Assunto",
    "memory": "Memória", "conversation": "Conversa", "space": "Espaço", "task": "Tarefa", "event": "Evento",
    "content": "Conteúdo", "document": "Documento", "sector": "Setor",
}
MEMORY_KINDS = ("fact", "preference", "decision", "idea", "note", "contact_info", "task", "event")
KIND_LABELS = {"fact": "Fato", "preference": "Preferência", "decision": "Decisão", "idea": "Ideia",
               "note": "Anotação", "contact_info": "Contato", "task": "Pendência", "event": "Compromisso"}


class NotFound(Exception):
    pass


class LockedError(Exception):
    """A IA tentou alterar um campo corrigido manualmente pelo usuário."""


def _j(v: Any) -> str:
    return orjson.dumps(v).decode()


class MemoryStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    # ------------------------------------------------------------------ histórico
    def _log(self, table: str, row_id: str, op: str, before: Any, after: Any, actor: str,
             operation_id: str | None = None) -> None:
        self.conn.execute(
            "INSERT INTO change_log(id, operation_id, table_name, row_id, op, before, after, actor, at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (new_id(), operation_id, table, row_id, op, _j(before) if before is not None else None,
             _j(after) if after is not None else None, actor, utc_now_iso()))

    def history(self, node_id: str, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM change_log WHERE row_id=? OR row_id IN "
            "(SELECT node_id FROM memory_item WHERE subject_id=?) ORDER BY at DESC, id DESC LIMIT ?",
            (node_id, node_id, limit))
        return [{"id": r["id"], "table": r["table_name"], "row_id": r["row_id"], "op": r["op"],
                 "before": orjson.loads(r["before"]) if r["before"] else None,
                 "after": orjson.loads(r["after"]) if r["after"] else None,
                 "actor": r["actor"], "at": r["at"]} for r in rows]

    # ------------------------------------------------------------------ nós
    def _node_row(self, node_id: str, include_deleted: bool = False) -> sqlite3.Row:
        cond = "" if include_deleted else " AND deleted_at IS NULL"
        row = self.conn.execute("SELECT * FROM node WHERE id=?" + cond, (node_id,)).fetchone()
        if row is None:
            raise NotFound(node_id)
        return row

    def node(self, node_id: str, include_deleted: bool = False) -> dict[str, Any]:
        r = self._node_row(node_id, include_deleted)
        return {"id": r["id"], "type": r["type"], "title": r["title"], "summary": r["summary"] or "",
                "space_id": r["space_id"], "verified": bool(r["verified"]),
                "locked_fields": orjson.loads(r["locked_fields"]), "created_by": r["created_by"],
                "updated_by": r["updated_by"], "created_at": r["created_at"], "updated_at": r["updated_at"],
                "deleted_at": r["deleted_at"], "type_label": TYPE_LABELS.get(r["type"], r["type"])}

    def create_entity(self, type_: str, title: str, summary: str | None = None, *, actor: str = "user",
                      aliases: list[str] | None = None, space_id: str | None = None,
                      operation_id: str | None = None) -> dict[str, Any]:
        title = " ".join(title.split())[:200]
        if not title:
            raise ValueError("o nome não pode ficar vazio")
        nid = new_id()
        now = utc_now_iso()
        with transaction(self.conn):
            self.conn.execute(
                "INSERT INTO node(id, type, title, summary, space_id, verified, created_by, updated_by, "
                "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (nid, type_, title, summary, space_id, int(actor == "user"), actor, actor, now, now))
            self._add_alias_tx(nid, title, actor)
            for a in aliases or []:
                self._add_alias_tx(nid, a, actor)
            self._log("node", nid, "insert", None, {"type": type_, "title": title, "summary": summary},
                      actor, operation_id)
            self._reindex(nid)
        return self.node(nid)

    def update_node(self, node_id: str, changes: dict[str, Any], *, actor: str,
                    operation_id: str | None = None) -> dict[str, Any]:
        allowed = {"title", "summary", "type", "verified"}
        before = self.node(node_id)
        locked = set(before["locked_fields"])
        sets, values, after = [], [], {}
        for k, v in changes.items():
            if k not in allowed:
                raise ValueError(f"campo desconhecido: {k}")
            if actor == "ai" and k in locked:
                raise LockedError(k)
            if k == "title":
                v = " ".join(str(v).split())[:200]
                if not v:
                    raise ValueError("o nome não pode ficar vazio")
            if k == "verified":
                v = int(bool(v))
            sets.append(f"{k}=?")
            values.append(v)
            after[k] = v
            if actor == "user" and k in ("title", "summary", "type"):
                locked.add(k)
        if not sets:
            return before
        with transaction(self.conn):
            self.conn.execute(
                f"UPDATE node SET {', '.join(sets)}, locked_fields=?, updated_by=?, updated_at=? WHERE id=?",
                (*values, _j(sorted(locked)), actor, utc_now_iso(), node_id))
            if "title" in after and before["type"] != "memory":
                self._add_alias_tx(node_id, after["title"], actor)
            self._log("node", node_id, "update", {k: before.get(k) for k in after}, after, actor, operation_id)
            self._reindex(node_id)
        return self.node(node_id)

    def delete_node(self, node_id: str, *, actor: str, operation_id: str | None = None) -> dict[str, Any]:
        """Exclusão lógica do nó, das relações e dos fatos sobre ele. Devolve dados para desfazer."""
        before = self.node(node_id)
        now = utc_now_iso()
        with transaction(self.conn):
            edge_ids = [r[0] for r in self.conn.execute(
                "SELECT id FROM edge WHERE (src_id=? OR dst_id=?) AND deleted_at IS NULL", (node_id, node_id))]
            fact_ids = [r[0] for r in self.conn.execute(
                "SELECT m.node_id FROM memory_item m JOIN node n ON n.id=m.node_id "
                "WHERE m.subject_id=? AND n.deleted_at IS NULL", (node_id,))]
            ids = [node_id, *fact_ids]
            self.conn.executemany("UPDATE node SET deleted_at=?, updated_at=? WHERE id=?",
                                  [(now, now, i) for i in ids])
            self.conn.executemany("UPDATE edge SET deleted_at=? WHERE id=?", [(now, e) for e in edge_ids])
            self.conn.executemany("DELETE FROM fts_node WHERE node_id=?", [(i,) for i in ids])
            self._log("node", node_id, "delete", {"title": before["title"], "type": before["type"]}, None,
                      actor, operation_id)
        return {"node_ids": ids, "edge_ids": edge_ids}

    def restore(self, payload: dict[str, Any], *, actor: str = "user") -> None:
        now = utc_now_iso()
        with transaction(self.conn):
            for i in payload.get("node_ids", []):
                self.conn.execute("UPDATE node SET deleted_at=NULL, updated_at=? WHERE id=?", (now, i))
                self._reindex(i)
            for e in payload.get("edge_ids", []):
                self.conn.execute("UPDATE edge SET deleted_at=NULL WHERE id=? AND NOT EXISTS ("
                                  "SELECT 1 FROM edge x WHERE x.id<>edge.id AND x.src_id=edge.src_id AND "
                                  "x.dst_id=edge.dst_id AND x.rel_type=edge.rel_type AND x.deleted_at IS NULL)",
                                  (e,))
            if payload.get("node_ids"):
                self._log("node", payload["node_ids"][0], "update", None, {"restored": True}, actor)

    def revert_ingest(self, payload: dict[str, Any], *, actor: str = "user") -> None:
        """Desfaz o que a extração automática gravou: remove fatos, relações e entidades criados
        (entidades só se nada mais depende delas) e reativa as versões substituídas."""
        now = utc_now_iso()
        with transaction(self.conn):
            for fid in payload.get("facts_created", []):
                self.conn.execute("UPDATE node SET deleted_at=?, updated_at=? WHERE id=? AND deleted_at IS NULL",
                                  (now, now, fid))
                self.conn.execute("UPDATE edge SET deleted_at=? WHERE src_id=? AND deleted_at IS NULL", (now, fid))
                self.conn.execute("DELETE FROM fts_node WHERE node_id=?", (fid,))
            for fid, text in payload.get("facts_updated", []):
                self.conn.execute("UPDATE memory_item SET text=? WHERE node_id=?", (text, fid))
                self.conn.execute("UPDATE node SET title=? WHERE id=?", (short_title(text), fid))
                self._reindex(fid)
            for old in payload.get("facts_superseded", []):
                self.conn.execute("UPDATE memory_item SET status='active', valid_to=NULL WHERE node_id=?", (old,))
            for eid in payload.get("edges_created", []):
                self.conn.execute("UPDATE edge SET deleted_at=? WHERE id=?", (now, eid))
            for nid in payload.get("entities_created", []):
                busy = self.conn.execute(
                    "SELECT 1 FROM edge e JOIN node o ON o.id = CASE WHEN e.src_id=? THEN e.dst_id ELSE e.src_id END "
                    "WHERE (e.src_id=? OR e.dst_id=?) AND e.deleted_at IS NULL AND o.type<>'conversation' LIMIT 1",
                    (nid, nid, nid)).fetchone()
                if busy:
                    continue
                self.conn.execute("UPDATE edge SET deleted_at=? WHERE (src_id=? OR dst_id=?) AND deleted_at IS NULL",
                                  (now, nid, nid))
                self.conn.execute("UPDATE node SET deleted_at=?, updated_at=? WHERE id=?", (now, now, nid))
                self.conn.execute("DELETE FROM fts_node WHERE node_id=?", (nid,))
            self._log("memory_item", payload.get("source_message_id") or "-", "delete", None,
                      {"reverted_extraction": True}, actor)

    # ------------------------------------------------------------------ apelidos
    def _add_alias_tx(self, node_id: str, alias: str, actor: str) -> str | None:
        alias = " ".join(alias.split())[:120]
        norm = normalize(alias)
        if not norm:
            return None
        aid = new_id()
        cur = self.conn.execute(
            "INSERT INTO alias(id, node_id, alias, alias_normalized, created_by, created_at) VALUES (?,?,?,?,?,?) "
            "ON CONFLICT(node_id, alias_normalized) DO NOTHING", (aid, node_id, alias, norm, actor, utc_now_iso()))
        return aid if cur.rowcount else None

    def add_alias(self, node_id: str, alias: str, *, actor: str) -> None:
        self._node_row(node_id)
        with transaction(self.conn):
            if self._add_alias_tx(node_id, alias, actor):
                self._log("alias", node_id, "insert", None, {"alias": alias}, actor)
            self._reindex(node_id)

    def remove_alias(self, node_id: str, alias: str, *, actor: str) -> None:
        with transaction(self.conn):
            self.conn.execute("DELETE FROM alias WHERE node_id=? AND alias_normalized=?", (node_id, normalize(alias)))
            self._log("alias", node_id, "delete", {"alias": alias}, None, actor)
            self._reindex(node_id)

    def aliases(self, node_id: str) -> list[str]:
        return [r[0] for r in self.conn.execute("SELECT alias FROM alias WHERE node_id=? ORDER BY created_at",
                                                (node_id,))]

    def find_by_alias(self, name: str, types: tuple[str, ...] | None = None) -> list[dict[str, Any]]:
        norm = normalize(name)
        rows = self.conn.execute(
            "SELECT DISTINCT n.id FROM alias a JOIN node n ON n.id=a.node_id "
            "WHERE a.alias_normalized=? AND n.deleted_at IS NULL", (norm,))
        out = [self.node(r[0]) for r in rows]
        return [n for n in out if not types or n["type"] in types]

    def candidates(self, name: str, types: tuple[str, ...] | None = None, limit: int = 10) -> list[dict[str, Any]]:
        q = fts_query(name, prefix=True, op="OR")
        if not q:
            return []
        rows = self.conn.execute(
            "SELECT f.node_id FROM fts_node f JOIN node n ON n.id=f.node_id WHERE fts_node MATCH ? "
            "AND n.deleted_at IS NULL AND n.type<>'memory' ORDER BY rank LIMIT ?",
            (f"{{title aliases}} : ({q})", limit))
        out = [self.node(r[0]) for r in rows]
        return [n for n in out if not types or n["type"] in types]

    # ------------------------------------------------------------------ fatos (memory_item)
    def create_memory(self, kind: str, text: str, *, subject_id: str | None, actor: str,
                      attribute: str | None = None, confidence: float | None = None, status: str = "active",
                      supersedes_id: str | None = None, source_message_id: str | None = None,
                      event_date: str | None = None, operation_id: str | None = None,
                      space_id: str | None = None) -> dict[str, Any]:
        if kind not in MEMORY_KINDS:
            raise ValueError(f"tipo de memória inválido: {kind}")
        text = " ".join(text.split())[:2000]
        if not text:
            raise ValueError("o texto não pode ficar vazio")
        nid = new_id()
        now = utc_now_iso()
        with transaction(self.conn):
            self.conn.execute(
                "INSERT INTO node(id, type, title, space_id, verified, created_by, updated_by, created_at, "
                "updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (nid, "memory", short_title(text), space_id, int(actor == "user"), actor, actor, now, now))
            self.conn.execute(
                "INSERT INTO memory_item(node_id, kind, text, subject_id, attribute, confidence, status, "
                "supersedes_id, source_message_id, event_date, valid_from) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (nid, kind, text, subject_id, attribute, confidence, status, supersedes_id, source_message_id,
                 event_date, now))
            if supersedes_id:
                self.conn.execute("UPDATE memory_item SET status='superseded', valid_to=? WHERE node_id=?",
                                  (now, supersedes_id))
                self._log("memory_item", supersedes_id, "update", {"status": "active"},
                          {"status": "superseded", "by": nid}, actor, operation_id)
            if subject_id:
                self.conn.execute(
                    "INSERT INTO edge(id, src_id, dst_id, rel_type, created_by, created_at, "
                    "confidence, source_node_id) "
                    "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                    (new_id(), nid, subject_id, "about", actor, now, confidence, None))
            self._log("memory_item", nid, "insert", None,
                      {"kind": kind, "text": text, "subject_id": subject_id, "status": status}, actor, operation_id)
            self._reindex(nid)
        return self.memory(nid)

    def memory(self, node_id: str) -> dict[str, Any]:
        r = self.conn.execute(
            "SELECT m.*, n.verified, n.locked_fields, n.created_by, n.created_at, n.updated_at, n.deleted_at, "
            "s.title AS subject_title, s.type AS subject_type, msg.conversation_id AS source_conversation_id "
            "FROM memory_item m JOIN node n ON n.id=m.node_id LEFT JOIN node s ON s.id=m.subject_id "
            "LEFT JOIN message msg ON msg.id=m.source_message_id WHERE m.node_id=?", (node_id,)).fetchone()
        if r is None:
            raise NotFound(node_id)
        return {"id": r["node_id"], "kind": r["kind"], "kind_label": KIND_LABELS.get(r["kind"], r["kind"]),
                "text": r["text"], "subject_id": r["subject_id"], "subject_title": r["subject_title"],
                "subject_type": r["subject_type"], "attribute": r["attribute"], "confidence": r["confidence"],
                "status": r["status"], "supersedes_id": r["supersedes_id"], "reinforced": r["reinforced"],
                "source_message_id": r["source_message_id"], "source_conversation_id": r["source_conversation_id"],
                "event_date": r["event_date"], "verified": bool(r["verified"]),
                "locked_fields": orjson.loads(r["locked_fields"]), "created_by": r["created_by"],
                "created_at": r["created_at"], "updated_at": r["updated_at"], "deleted_at": r["deleted_at"]}

    def memories_of(self, subject_id: str, include_inactive: bool = False) -> list[dict[str, Any]]:
        cond = "" if include_inactive else " AND m.status IN ('active','suggested')"
        rows = self.conn.execute(
            "SELECT m.node_id FROM memory_item m JOIN node n ON n.id=m.node_id "
            "WHERE m.subject_id=? AND n.deleted_at IS NULL" + cond + " ORDER BY n.created_at DESC", (subject_id,))
        return [self.memory(r[0]) for r in rows]

    def memories(self, *, status: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        cond = " AND m.status=?" if status else ""
        args: tuple = (status, limit) if status else (limit,)
        rows = self.conn.execute(
            "SELECT m.node_id FROM memory_item m JOIN node n ON n.id=m.node_id WHERE n.deleted_at IS NULL"
            + cond + " ORDER BY n.updated_at DESC LIMIT ?", args)
        return [self.memory(r[0]) for r in rows]

    def update_memory(self, node_id: str, changes: dict[str, Any], *, actor: str,
                      operation_id: str | None = None) -> dict[str, Any]:
        before = self.memory(node_id)
        locked = set(before["locked_fields"])
        allowed = {"text", "kind", "status", "subject_id", "event_date"}
        sets, values, after = [], [], {}
        for k, v in changes.items():
            if k not in allowed:
                raise ValueError(f"campo desconhecido: {k}")
            if actor == "ai" and k in locked:
                raise LockedError(k)
            if k == "kind" and v not in MEMORY_KINDS:
                raise ValueError("tipo inválido")
            if k == "text":
                v = " ".join(str(v).split())[:2000]
                if not v:
                    raise ValueError("o texto não pode ficar vazio")
            sets.append(f"{k}=?")
            values.append(v)
            after[k] = v
            if actor == "user":
                locked.add(k)
        if not sets:
            return before
        now = utc_now_iso()
        with transaction(self.conn):
            self.conn.execute(f"UPDATE memory_item SET {', '.join(sets)} WHERE node_id=?", (*values, node_id))
            title_sql = ", title=?" if "text" in after else ""
            title_args = (short_title(after["text"]),) if "text" in after else ()
            self.conn.execute(
                f"UPDATE node SET locked_fields=?, updated_by=?, updated_at=?, verified=?{title_sql} WHERE id=?",
                (_j(sorted(locked)), actor, now, int(actor == "user" or before["verified"]), *title_args, node_id))
            if "subject_id" in after:
                self.conn.execute(
                    "UPDATE edge SET deleted_at=? WHERE src_id=? AND rel_type='about' "
                    "AND deleted_at IS NULL", (now, node_id))
                if after["subject_id"]:
                    self.conn.execute(
                        "INSERT INTO edge(id, src_id, dst_id, rel_type, created_by, created_at) VALUES (?,?,?,?,?,?) "
                        "ON CONFLICT DO NOTHING", (new_id(), node_id, after["subject_id"], "about", actor, now))
            self._log("memory_item", node_id, "update", {k: before.get(k) for k in after}, after, actor, operation_id)
            self._reindex(node_id)
        return self.memory(node_id)

    def review(self, node_id: str, accept: bool, *, actor: str = "user") -> dict[str, Any]:
        """Aceita (vira ativa e confirmada) ou rejeita uma memória sugerida pela IA."""
        m = self.memory(node_id)
        now = utc_now_iso()
        with transaction(self.conn):
            if accept:
                if m["attribute"]:
                    for old in self.conn.execute(
                            "SELECT node_id FROM memory_item WHERE subject_id IS ? AND attribute=? AND status='active' "
                            "AND node_id<>?", (m["subject_id"], m["attribute"], node_id)).fetchall():
                        self.conn.execute("UPDATE memory_item SET status='superseded', valid_to=? WHERE node_id=?",
                                          (now, old[0]))
                        self.conn.execute("UPDATE memory_item SET supersedes_id=? WHERE node_id=?", (old[0], node_id))
                self.conn.execute("UPDATE memory_item SET status='active' WHERE node_id=?", (node_id,))
                self.conn.execute("UPDATE node SET verified=1, updated_by=?, updated_at=? WHERE id=?",
                                  (actor, now, node_id))
            else:
                self.conn.execute(
                    "UPDATE memory_item SET status='rejected', valid_to=? WHERE node_id=?", (now, node_id))
                self.conn.execute("DELETE FROM fts_node WHERE node_id=?", (node_id,))
            self._log("memory_item", node_id, "update", {"status": m["status"]},
                      {"status": "active" if accept else "rejected"}, actor)
            if accept:
                self._reindex(node_id)
        return self.memory(node_id)

    def reinforce(self, node_id: str, confidence: float | None) -> None:
        with transaction(self.conn):
            self.conn.execute(
                "UPDATE memory_item SET reinforced=reinforced+1, confidence=MAX(COALESCE(confidence,0), ?) "
                "WHERE node_id=?", (confidence or 0, node_id))
            self.conn.execute("UPDATE node SET updated_at=? WHERE id=?", (utc_now_iso(), node_id))

    # ------------------------------------------------------------------ relações
    def add_edge(self, src: str, dst: str, rel: str, *, actor: str, confidence: float | None = None,
                 source_node_id: str | None = None, operation_id: str | None = None,
                 props: dict[str, Any] | None = None) -> dict[str, Any]:
        if src == dst:
            raise ValueError("um item não pode se relacionar com ele mesmo")
        self._node_row(src)
        self._node_row(dst)
        if not self.conn.execute("SELECT 1 FROM rel_type WHERE code=?", (rel,)).fetchone():
            raise ValueError(f"tipo de relação desconhecido: {rel}")
        existing = self.conn.execute(
            "SELECT id FROM edge WHERE deleted_at IS NULL AND ((src_id=? AND dst_id=? AND rel_type=?) OR "
            "(src_id=? AND dst_id=? AND rel_type=(SELECT inverse_code FROM rel_type WHERE code=?)))",
            (src, dst, rel, dst, src, rel)).fetchone()
        if existing:
            return {**self.edge(existing[0]), "new": False}
        eid = new_id()
        with transaction(self.conn):
            self.conn.execute(
                "INSERT INTO edge(id, src_id, dst_id, rel_type, confidence, source_node_id, props, created_by, "
                "created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (eid, src, dst, rel, confidence, source_node_id, _j(props or {}), actor, utc_now_iso()))
            self._log("edge", eid, "insert", None, {"src": src, "dst": dst, "rel": rel}, actor, operation_id)
        return {**self.edge(eid), "new": True}

    def edge(self, edge_id: str) -> dict[str, Any]:
        r = self.conn.execute(
            "SELECT e.*, t.label_pt, a.title AS src_title, a.type AS src_type, "
            "b.title AS dst_title, b.type AS dst_type "
            "FROM edge e JOIN rel_type t ON t.code=e.rel_type JOIN node a ON a.id=e.src_id "
            "JOIN node b ON b.id=e.dst_id "
            "WHERE e.id=?", (edge_id,)).fetchone()
        if r is None:
            raise NotFound(edge_id)
        return {"id": r["id"], "src": r["src_id"], "dst": r["dst_id"], "rel": r["rel_type"], "label": r["label_pt"],
                "src_title": r["src_title"], "src_type": r["src_type"], "dst_title": r["dst_title"],
                "dst_type": r["dst_type"], "created_by": r["created_by"], "created_at": r["created_at"],
                "confidence": r["confidence"], "deleted_at": r["deleted_at"]}

    def delete_edge(self, edge_id: str, *, actor: str, operation_id: str | None = None) -> dict[str, Any]:
        e = self.edge(edge_id)
        with transaction(self.conn):
            self.conn.execute("UPDATE edge SET deleted_at=? WHERE id=?", (utc_now_iso(), edge_id))
            self._log("edge", edge_id, "delete", {"src": e["src"], "dst": e["dst"], "rel": e["rel"]}, None, actor,
                      operation_id)
        return {"edge_ids": [edge_id]}

    def relations(self, node_id: str) -> list[dict[str, Any]]:
        """Relações do nó vistas a partir dele (usa o rótulo inverso quando ele é o destino)."""
        rows = self.conn.execute(
            "SELECT e.id, e.rel_type, e.src_id, e.dst_id, e.created_by, t.label_pt, inv.label_pt AS inv_label, "
            "o.id AS other_id, o.title AS other_title, o.type AS other_type "
            "FROM edge e JOIN rel_type t ON t.code=e.rel_type LEFT JOIN rel_type inv ON inv.code=t.inverse_code "
            "JOIN node o ON o.id = CASE WHEN e.src_id=? THEN e.dst_id ELSE e.src_id END "
            "WHERE (e.src_id=? OR e.dst_id=?) AND e.deleted_at IS NULL AND o.deleted_at IS NULL "
            "AND o.type<>'memory' ORDER BY e.created_at DESC", (node_id, node_id, node_id))
        out = []
        for r in rows:
            outgoing = r["src_id"] == node_id
            out.append({"id": r["id"], "rel": r["rel_type"],
                        "label": r["label_pt"] if outgoing else (r["inv_label"] or r["label_pt"]),
                        "other_id": r["other_id"], "other_title": r["other_title"], "other_type": r["other_type"],
                        "other_type_label": TYPE_LABELS.get(r["other_type"], r["other_type"]),
                        "created_by": r["created_by"]})
        return out

    def rel_types(self) -> list[dict[str, Any]]:
        return [{"code": r[0], "label": r[1]} for r in self.conn.execute(
            "SELECT code, label_pt FROM rel_type ORDER BY label_pt")]

    # ------------------------------------------------------------------ grafo
    def graph(self, center: str | None = None, depth: int = 1, types: list[str] | None = None,
              limit: int = 250, include_memories: bool = False) -> dict[str, Any]:
        """Subgrafo carregado sob demanda: vizinhança de um nó (1–2 níveis) ou visão geral
        com os nós mais conectados. Nunca carrega o grafo inteiro."""
        hidden = () if include_memories else ("memory",)
        def type_ok(t):
            return (not types or t in types) and t not in hidden
        if center:
            self._node_row(center)
            ids = {center}
            frontier = {center}
            for _ in range(max(1, min(depth, 3))):
                nxt: set[str] = set()
                for nid in frontier:
                    for r in self.conn.execute(
                            "SELECT CASE WHEN e.src_id=? THEN e.dst_id ELSE e.src_id END AS o, n.type FROM edge e "
                            "JOIN node n ON n.id = CASE WHEN e.src_id=? THEN e.dst_id ELSE e.src_id END "
                            "WHERE (e.src_id=? OR e.dst_id=?) AND e.deleted_at IS NULL AND n.deleted_at IS NULL "
                            "LIMIT ?", (nid, nid, nid, nid, limit)):
                        if type_ok(r["type"]) and r["o"] not in ids:
                            nxt.add(r["o"])
                ids |= nxt
                frontier = nxt
                if len(ids) >= limit:
                    break
            ids = set(list(ids)[:limit]) | {center}
        else:
            placeholders = ",".join("?" for _ in hidden) or "''"
            rows = self.conn.execute(
                f"SELECT n.id, n.type, (SELECT COUNT(*) FROM edge e WHERE (e.src_id=n.id OR e.dst_id=n.id) "
                f"AND e.deleted_at IS NULL) AS deg FROM node n WHERE n.deleted_at IS NULL "
                f"AND n.type NOT IN ({placeholders}) AND n.type<>'conversation' "
                # documentos soltos (uma pasta tem centenas) só aparecem quando ligados a algo
                f"AND NOT (n.type='document' AND NOT EXISTS (SELECT 1 FROM edge d WHERE d.src_id=n.id "
                f"AND d.deleted_at IS NULL)) "
                f"ORDER BY deg DESC, n.updated_at DESC LIMIT ?", (*hidden, limit * 2))
            ids = {r["id"] for r in rows if type_ok(r["type"])}
            ids = set(list(ids)[:limit])
        return self._subgraph(ids)

    def _subgraph(self, ids: set[str]) -> dict[str, Any]:
        if not ids:
            return {"nodes": [], "edges": []}
        ph = ",".join("?" for _ in ids)
        nodes = []
        for r in self.conn.execute(
                f"SELECT n.id, n.type, n.title, n.verified, (SELECT COUNT(*) FROM edge e WHERE (e.src_id=n.id OR "
                f"e.dst_id=n.id) AND e.deleted_at IS NULL) AS deg FROM node n WHERE n.id IN ({ph})", tuple(ids)):
            nodes.append({"id": r["id"], "type": r["type"], "label": r["title"], "degree": r["deg"],
                          "verified": bool(r["verified"]), "type_label": TYPE_LABELS.get(r["type"], r["type"])})
        edges = [{"id": r["id"], "source": r["src_id"], "target": r["dst_id"], "rel": r["rel_type"],
                  "label": r["label_pt"]} for r in self.conn.execute(
            f"SELECT e.id, e.src_id, e.dst_id, e.rel_type, t.label_pt FROM edge e JOIN rel_type t ON t.code=e.rel_type "
            f"WHERE e.deleted_at IS NULL AND e.src_id IN ({ph}) AND e.dst_id IN ({ph})", (*ids, *ids))]
        return {"nodes": nodes, "edges": edges}

    def list_nodes(self, types: list[str] | None = None, query: str = "", limit: int = 200) -> list[dict[str, Any]]:
        args: list[Any] = []
        cond = "n.deleted_at IS NULL AND n.type<>'conversation'"
        if types:
            cond += f" AND n.type IN ({','.join('?' for _ in types)})"
            args += types
        if query.strip():
            q = fts_query(query)
            if not q:
                return []
            cond += " AND n.id IN (SELECT node_id FROM fts_node WHERE fts_node MATCH ?)"
            args.append(q)
        rows = self.conn.execute(
            f"SELECT n.id FROM node n WHERE {cond} ORDER BY n.updated_at DESC LIMIT ?", (*args, limit))
        return [self.node(r[0]) for r in rows]

    # ------------------------------------------------------------------ mesclagem
    def suggest_merge(self, a: str, b: str, score: float, reason: str) -> None:
        a, b = sorted((a, b))
        with transaction(self.conn):
            self.conn.execute(
                "INSERT INTO merge_suggestion(id, node_a, node_b, score, reason, created_at) VALUES (?,?,?,?,?,?) "
                "ON CONFLICT DO NOTHING", (new_id(), a, b, score, reason, utc_now_iso()))

    def suggestions(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT s.*, a.title AS ta, a.type AS ya, b.title AS tb, b.type AS yb FROM merge_suggestion s "
            "JOIN node a ON a.id=s.node_a JOIN node b ON b.id=s.node_b WHERE s.status='open' "
            "AND a.deleted_at IS NULL AND b.deleted_at IS NULL ORDER BY s.created_at DESC")
        return [{"id": r["id"], "node_a": r["node_a"], "node_b": r["node_b"], "title_a": r["ta"], "title_b": r["tb"],
                 "type_a": r["ya"], "type_b": r["yb"], "score": r["score"], "reason": r["reason"]} for r in rows]

    def resolve_suggestion(self, sid: str, status: str) -> None:
        with transaction(self.conn):
            self.conn.execute("UPDATE merge_suggestion SET status=?, resolved_at=? WHERE id=?",
                              (status, utc_now_iso(), sid))

    def merge(self, keep: str, merge: str, *, actor: str, operation_id: str | None = None) -> dict[str, Any]:
        """Move relações, fatos e apelidos de `merge` para `keep` e exclui `merge` (desfazível)."""
        if keep == merge:
            raise ValueError("escolha dois itens diferentes")
        k, m = self.node(keep), self.node(merge)
        now = utc_now_iso()
        payload: dict[str, Any] = {"keep": keep, "merge": merge, "moved_src": [], "moved_dst": [],
                                   "dropped_edges": [], "facts": [], "aliases": []}
        with transaction(self.conn):
            for r in self.conn.execute("SELECT id, src_id, dst_id, rel_type FROM edge WHERE (src_id=? OR dst_id=?) "
                                       "AND deleted_at IS NULL", (merge, merge)).fetchall():
                new_src = keep if r["src_id"] == merge else r["src_id"]
                new_dst = keep if r["dst_id"] == merge else r["dst_id"]
                dup = new_src == new_dst or self.conn.execute(
                    "SELECT 1 FROM edge WHERE src_id=? AND dst_id=? AND rel_type=? AND deleted_at IS NULL",
                    (new_src, new_dst, r["rel_type"])).fetchone()
                if dup:
                    self.conn.execute("UPDATE edge SET deleted_at=? WHERE id=?", (now, r["id"]))
                    payload["dropped_edges"].append(r["id"])
                else:
                    self.conn.execute("UPDATE edge SET src_id=?, dst_id=? WHERE id=?", (new_src, new_dst, r["id"]))
                    payload["moved_src" if r["src_id"] == merge else "moved_dst"].append(r["id"])
            payload["facts"] = [r[0] for r in self.conn.execute(
                "SELECT node_id FROM memory_item WHERE subject_id=?", (merge,))]
            self.conn.execute("UPDATE memory_item SET subject_id=? WHERE subject_id=?", (keep, merge))
            for a in self.conn.execute("SELECT alias FROM alias WHERE node_id=?", (merge,)).fetchall():
                if self._add_alias_tx(keep, a[0], actor):
                    payload["aliases"].append(a[0])
            if not k["summary"] and m["summary"]:
                self.conn.execute("UPDATE node SET summary=? WHERE id=?", (m["summary"], keep))
                payload["summary_copied"] = True
            payload["refs"] = self._move_refs(merge, keep)
            self.conn.execute("UPDATE node SET deleted_at=?, updated_at=? WHERE id=?", (now, now, merge))
            self.conn.execute("DELETE FROM fts_node WHERE node_id=?", (merge,))
            self.conn.execute("UPDATE merge_suggestion SET status='merged', resolved_at=? WHERE status='open' AND "
                              "((node_a=? AND node_b=?) OR (node_a=? AND node_b=?))", (now, keep, merge, merge, keep))
            self._log("node", keep, "update", None, {"merged": m["title"], "merged_id": merge}, actor, operation_id)
            self._reindex(keep)
        return payload

    def unmerge(self, payload: dict[str, Any], *, actor: str = "user") -> None:
        keep, merge = payload["keep"], payload["merge"]
        with transaction(self.conn):
            self.conn.execute("UPDATE node SET deleted_at=NULL, updated_at=? WHERE id=?", (utc_now_iso(), merge))
            for e in payload["moved_src"]:
                self.conn.execute("UPDATE edge SET src_id=? WHERE id=?", (merge, e))
            for e in payload["moved_dst"]:
                self.conn.execute("UPDATE edge SET dst_id=? WHERE id=?", (merge, e))
            for e in payload["dropped_edges"]:
                self.conn.execute("UPDATE edge SET deleted_at=NULL WHERE id=?", (e,))
            for f in payload["facts"]:
                self.conn.execute("UPDATE memory_item SET subject_id=? WHERE node_id=?", (merge, f))
            for a in payload["aliases"]:
                self.conn.execute("DELETE FROM alias WHERE node_id=? AND alias_normalized=?", (keep, normalize(a)))
            if payload.get("summary_copied"):
                self.conn.execute("UPDATE node SET summary=NULL WHERE id=?", (keep,))
            for table, col, key_col, key in payload.get("refs", []):
                if (table, col, key_col) in _ENTITY_REFS:
                    self.conn.execute(f"UPDATE {table} SET {col}=? WHERE {key_col}=?", (merge, key))
            self._log("node", keep, "update", None, {"unmerged": merge}, actor)
            self._reindex(keep)
            self._reindex(merge)

    def _move_refs(self, old: str, new: str) -> list[list[str]]:
        """Cadastros de outras telas (projetos, conteúdos, contatos, espaços) passam a apontar para `new`."""
        moved: list[list[str]] = []
        for table, col, key_col in _ENTITY_REFS:
            try:
                keys = [r[0] for r in self.conn.execute(f"SELECT {key_col} FROM {table} WHERE {col}=?", (old,))]
            except sqlite3.OperationalError:   # tabela de uma fase ainda não instalada
                continue
            for key in keys:
                self.conn.execute(f"UPDATE {table} SET {col}=? WHERE {key_col}=?", (new, key))
                moved.append([table, col, key_col, key])
        return moved

    # ------------------------------------------------------------------ índice textual
    def _reindex(self, node_id: str) -> None:
        r = self.conn.execute("SELECT id, type, title, summary, deleted_at FROM node WHERE id=?", (node_id,)).fetchone()
        self.conn.execute("DELETE FROM fts_node WHERE node_id=?", (node_id,))
        if r is None or r["deleted_at"]:
            return
        body = r["summary"] or ""
        if r["type"] == "memory":
            m = self.conn.execute("SELECT text FROM memory_item WHERE node_id=?", (node_id,)).fetchone()
            body = m["text"] if m else body
        aliases = " ".join(self.aliases(node_id))
        self.conn.execute("INSERT INTO fts_node(node_id, title, aliases, body) VALUES (?,?,?,?)",
                          (node_id, r["title"], aliases, body))

    def reindex(self, node_id: str) -> None:
        """Atualiza a busca textual de um nó (usar depois de mudar título, descrição ou apelidos)."""
        with transaction(self.conn):
            self._reindex(node_id)

    def reindex_all(self) -> int:
        ids = [r[0] for r in self.conn.execute("SELECT id FROM node WHERE deleted_at IS NULL")]
        with transaction(self.conn):
            for i in ids:
                self._reindex(i)
        return len(ids)

    def text_search(self, query: str, limit: int = 30) -> list[tuple[str, float]]:
        q = fts_query(query)
        if not q:
            return []
        rows = self.conn.execute(
            "SELECT f.node_id, bm25(fts_node, 0, 4.0, 3.0, 1.0) AS score FROM fts_node f JOIN node n ON n.id=f.node_id "
            "WHERE fts_node MATCH ? AND n.deleted_at IS NULL AND n.type<>'conversation' "
            "AND n.id NOT IN (SELECT node_id FROM memory_item WHERE status IN ('superseded','rejected')) "
            "ORDER BY score LIMIT ?", (q, limit))
        return [(r[0], -r[1]) for r in rows]

    def stats(self) -> dict[str, int]:
        counts = {r[0]: r[1] for r in self.conn.execute(
            "SELECT type, COUNT(*) FROM node WHERE deleted_at IS NULL GROUP BY type")}
        counts["edges"] = self.conn.execute("SELECT COUNT(*) FROM edge WHERE deleted_at IS NULL").fetchone()[0]
        counts["suggestions"] = len(self.suggestions())
        counts["pending_review"] = self.conn.execute(
            "SELECT COUNT(*) FROM memory_item m JOIN node n ON n.id=m.node_id WHERE m.status='suggested' "
            "AND n.deleted_at IS NULL").fetchone()[0]
        return counts
