"""Registro de auditoria das ações (da IA e do usuário) e dados para desfazer."""

from __future__ import annotations

import sqlite3
from typing import Any

import orjson

from struturaai.core.db.connection import transaction
from struturaai.shared.ids import new_id
from struturaai.shared.timeutil import utc_now_iso


def _row(r: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": r["id"],
        "tool": r["tool"],
        "category": r["category"],
        "label": r["label"] or r["tool"],
        "args": orjson.loads(r["args"]),
        "requested_by": r["requested_by"],
        "conversation_id": r["conversation_id"],
        "message_id": r["message_id"],
        "decision": r["decision"],
        "status": r["status"],
        "result": orjson.loads(r["result"]) if r["result"] else None,
        "error": r["error"],
        "can_undo": bool(r["undo_payload"]) and r["undone_at"] is None and r["status"] == "done",
        "undone_at": r["undone_at"],
        "created_at": r["created_at"],
        "finished_at": r["finished_at"],
    }


class OperationRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def create(self, *, tool: str, category: str, label: str, args: dict[str, Any], requested_by: str,
               decision: str, status: str, conversation_id: str | None = None,
               message_id: str | None = None) -> dict[str, Any]:
        oid = new_id()
        with transaction(self._conn):
            self._conn.execute(
                "INSERT INTO operation(id, tool, category, label, args, requested_by, conversation_id, "
                "message_id, decision, status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (oid, tool, category, label, orjson.dumps(args).decode(), requested_by, conversation_id,
                 message_id, decision, status, utc_now_iso()))
        return self.get(oid)

    def finish(self, oid: str, *, status: str, decision: str | None = None, result: Any = None,
               error: str | None = None, undo_payload: Any = None) -> dict[str, Any]:
        sets = ["status=?", "finished_at=?"]
        values: list[Any] = [status, utc_now_iso()]
        if decision:
            sets.append("decision=?")
            values.append(decision)
        if result is not None:
            sets.append("result=?")
            values.append(orjson.dumps(result).decode())
        if error is not None:
            sets.append("error=?")
            values.append(error[:500])
        if undo_payload is not None:
            sets.append("undo_payload=?")
            values.append(orjson.dumps(undo_payload).decode())
        with transaction(self._conn):
            self._conn.execute(f"UPDATE operation SET {', '.join(sets)} WHERE id=?", (*values, oid))
        return self.get(oid)

    def get(self, oid: str) -> dict[str, Any]:
        r = self._conn.execute("SELECT * FROM operation WHERE id=?", (oid,)).fetchone()
        if r is None:
            raise KeyError(oid)
        return _row(r)

    def undo_payload(self, oid: str) -> Any:
        r = self._conn.execute("SELECT undo_payload FROM operation WHERE id=?", (oid,)).fetchone()
        return orjson.loads(r["undo_payload"]) if r and r["undo_payload"] else None

    def mark_undone(self, oid: str) -> dict[str, Any]:
        with transaction(self._conn):
            self._conn.execute("UPDATE operation SET undone_at=? WHERE id=?", (utc_now_iso(), oid))
        return self.get(oid)

    def list(self, limit: int = 100, before: str | None = None) -> list[dict[str, Any]]:
        if before:
            rows = self._conn.execute("SELECT * FROM operation WHERE id < ? ORDER BY id DESC LIMIT ?",
                                      (before, limit))
        else:
            rows = self._conn.execute("SELECT * FROM operation ORDER BY id DESC LIMIT ?", (limit,))
        return [_row(r) for r in rows]

    def expire_pending(self) -> int:
        """Ao iniciar: confirmações que ficaram pendentes (queda do Core) são canceladas."""
        with transaction(self._conn):
            cur = self._conn.execute(
                "UPDATE operation SET status='expired', decision='denied', finished_at=? WHERE status='pending'",
                (utc_now_iso(),))
        return cur.rowcount
