"""Conversas e mensagens. Cada conversa é um nó do grafo (type='conversation')."""

from __future__ import annotations

import sqlite3
from typing import Any

import orjson

from struturaai.core.db.connection import transaction
from struturaai.shared.ids import new_id
from struturaai.shared.timeutil import utc_now_iso

DEFAULT_TITLE = "Nova conversa"


class NotFoundError(Exception):
    pass


def _conversation_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "title": row["title"],
        "pinned": bool(row["pinned"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "last_message_at": row["last_message_at"],
        "message_count": row["message_count"],
        "space_id": row["space_id"] if row["space_title"] is not None else None,
        "space_title": row["space_title"] or "",
    }


def _message_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "conversation_id": row["conversation_id"],
        "role": row["role"],
        "content": row["content"],
        "status": row["status"],
        "model": row["model_used"],
        "function": row["function_used"],
        "routed_by": row["routed_by"],
        "token_in": row["token_in"],
        "token_out": row["token_out"],
        "error": row["error"],
        "meta": orjson.loads(row["meta"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


_CONV_SELECT = (
    "SELECT n.id, n.title, n.created_at, n.updated_at, c.pinned, c.last_message_at, n.space_id, "
    "s.title AS space_title, "
    "(SELECT COUNT(*) FROM message m WHERE m.conversation_id = n.id) AS message_count "
    "FROM node n JOIN conversation c ON c.node_id = n.id "
    "LEFT JOIN node s ON s.id = n.space_id AND s.deleted_at IS NULL "
)


class ConversationRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    # --- conversas -------------------------------------------------------
    def create(self, title: str = DEFAULT_TITLE, space_id: str | None = None) -> dict[str, Any]:
        cid = new_id()
        now = utc_now_iso()
        if space_id and not self._conn.execute("SELECT 1 FROM node WHERE id=? AND type='space' AND deleted_at IS NULL",
                                               (space_id,)).fetchone():
            raise NotFoundError(space_id)
        with transaction(self._conn):
            self._conn.execute(
                "INSERT INTO node(id, type, title, space_id, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                (cid, "conversation", title.strip() or DEFAULT_TITLE, space_id, now, now),
            )
            self._conn.execute("INSERT INTO conversation(node_id) VALUES (?)", (cid,))
        return self.get(cid)

    def get(self, cid: str, include_deleted: bool = False) -> dict[str, Any]:
        cond = "" if include_deleted else " AND n.deleted_at IS NULL"
        row = self._conn.execute(_CONV_SELECT + "WHERE n.id = ?" + cond, (cid,)).fetchone()
        if row is None:
            raise NotFoundError(cid)
        return _conversation_row(row)

    def title_state(self, cid: str) -> dict[str, Any]:
        row = self._conn.execute("SELECT title, locked_fields FROM node WHERE id=? AND type='conversation'",
                                 (cid,)).fetchone()
        if row is None:
            raise NotFoundError(cid)
        return {"title": row["title"], "locked_fields": row["locked_fields"]}

    def restore_title_state(self, cid: str, state: dict[str, Any]) -> dict[str, Any]:
        with transaction(self._conn):
            self._conn.execute("UPDATE node SET title=?, locked_fields=?, updated_at=? WHERE id=?",
                               (state["title"], state["locked_fields"], utc_now_iso(), cid))
        return self.get(cid)

    def restore(self, cid: str) -> dict[str, Any]:
        """Desfaz a exclusão (lógica) de uma conversa."""
        with transaction(self._conn):
            cur = self._conn.execute(
                "UPDATE node SET deleted_at=NULL, updated_at=? WHERE id=? AND type='conversation'",
                (utc_now_iso(), cid))
            if cur.rowcount == 0:
                raise NotFoundError(cid)
        return self.get(cid)

    def list(self, limit: int = 200, space_id: str | None = None) -> list[dict[str, Any]]:
        cond, args = "", []
        if space_id:
            cond = " AND n.space_id = ?"
            args.append(space_id)
        rows = self._conn.execute(
            _CONV_SELECT + "WHERE n.deleted_at IS NULL" + cond +
            " ORDER BY c.pinned DESC, COALESCE(c.last_message_at, n.created_at) DESC LIMIT ?",
            (*args, limit),
        )
        return [_conversation_row(r) for r in rows]

    def set_space(self, cid: str, space_id: str | None) -> dict[str, Any]:
        """Leva a conversa para um espaço (ou de volta para o geral, com None)."""
        self.get(cid)
        if space_id and not self._conn.execute("SELECT 1 FROM node WHERE id=? AND type='space' AND deleted_at IS NULL",
                                               (space_id,)).fetchone():
            raise NotFoundError(space_id)
        with transaction(self._conn):
            self._conn.execute("UPDATE node SET space_id=?, updated_at=? WHERE id=?", (space_id, utc_now_iso(), cid))
        return self.get(cid)

    def rename(self, cid: str, title: str) -> dict[str, Any]:
        title = title.strip()
        if not title:
            raise ValueError("o título não pode ficar vazio")
        with transaction(self._conn):
            cur = self._conn.execute(
                "UPDATE node SET title=?, updated_at=?, locked_fields=json_insert(locked_fields,'$[#]','title') "
                "WHERE id=? AND deleted_at IS NULL",
                (title[:200], utc_now_iso(), cid),
            )
            if cur.rowcount == 0:
                raise NotFoundError(cid)
        return self.get(cid)

    def set_auto_title(self, cid: str, title: str) -> bool:
        """Título automático: nunca sobrescreve um título definido pelo usuário."""
        title = " ".join(title.split())[:80]
        if not title:
            return False
        with transaction(self._conn):
            cur = self._conn.execute(
                "UPDATE node SET title=?, updated_at=? WHERE id=? AND deleted_at IS NULL "
                "AND NOT EXISTS (SELECT 1 FROM json_each(node.locked_fields) WHERE value='title')",
                (title, utc_now_iso(), cid),
            )
        return cur.rowcount > 0

    def delete(self, cid: str) -> None:
        now = utc_now_iso()
        with transaction(self._conn):
            cur = self._conn.execute(
                "UPDATE node SET deleted_at=?, updated_at=? WHERE id=? AND type='conversation' "
                "AND deleted_at IS NULL", (now, now, cid))
            if cur.rowcount == 0:
                raise NotFoundError(cid)

    # --- mensagens -------------------------------------------------------
    def add_message(self, cid: str, role: str, content: str, *, status: str = "complete",
                    model: str | None = None, meta: dict | None = None) -> dict[str, Any]:
        self.get(cid)
        mid = new_id()
        now = utc_now_iso()
        with transaction(self._conn):
            self._conn.execute(
                "INSERT INTO message(id, conversation_id, role, content, status, model_used, meta, "
                "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (mid, cid, role, content, status, model, orjson.dumps(meta or {}).decode(), now, now),
            )
            self._conn.execute("UPDATE conversation SET last_message_at=? WHERE node_id=?", (now, cid))
            self._conn.execute("UPDATE node SET updated_at=? WHERE id=?", (now, cid))
        return self.get_message(mid)

    def update_message(self, mid: str, **fields: Any) -> dict[str, Any]:
        allowed = {"content", "status", "model_used", "function_used", "routed_by", "token_in", "token_out",
                   "error", "meta"}
        sets, values = [], []
        for k, v in fields.items():
            if k not in allowed:
                raise ValueError(k)
            sets.append(f"{k}=?")
            values.append(orjson.dumps(v).decode() if k == "meta" else v)
        sets.append("updated_at=?")
        values.append(utc_now_iso())
        with transaction(self._conn):
            self._conn.execute(f"UPDATE message SET {', '.join(sets)} WHERE id=?", (*values, mid))
        return self.get_message(mid)

    def get_message(self, mid: str) -> dict[str, Any]:
        row = self._conn.execute("SELECT * FROM message WHERE id=?", (mid,)).fetchone()
        if row is None:
            raise NotFoundError(mid)
        return _message_row(row)

    def messages(self, cid: str) -> list[dict[str, Any]]:
        self.get(cid)
        rows = self._conn.execute(
            "SELECT * FROM message WHERE conversation_id=? ORDER BY created_at, id", (cid,))
        return [_message_row(r) for r in rows]

    def mark_interrupted_streams(self) -> int:
        """Ao iniciar, mensagens que ficaram 'streaming' (queda do Core) viram 'cancelled'."""
        with transaction(self._conn):
            cur = self._conn.execute(
                "UPDATE message SET status='cancelled', updated_at=? WHERE status='streaming'",
                (utc_now_iso(),))
        return cur.rowcount

    def search(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        """Busca textual (sem acento) nas mensagens das conversas não excluídas."""
        terms = [t for t in query.replace('"', " ").split() if t]
        if not terms:
            return []
        fts_query = " ".join(f'"{t}"*' for t in terms)
        rows = self._conn.execute(
            "SELECT m.*, n.title AS conv_title, snippet(fts_message, 0, '[', ']', '…', 12) AS snip FROM fts_message "
            "JOIN message m ON m.rowid = fts_message.rowid "
            "JOIN node n ON n.id = m.conversation_id AND n.deleted_at IS NULL "
            "WHERE fts_message MATCH ? ORDER BY rank LIMIT ?", (fts_query, limit))
        out = []
        for r in rows:
            d = _message_row(r)
            d["snippet"] = r["snip"]
            d["conversation_title"] = r["conv_title"]
            out.append(d)
        return out
