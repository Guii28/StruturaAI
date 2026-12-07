"""Perfis das funções da IA. Valores nulos herdam as configurações gerais do Ollama."""

from __future__ import annotations

import sqlite3
from typing import Any

from struturaai.core.ai.functions import BY_CODE
from struturaai.core.db.connection import transaction
from struturaai.shared.timeutil import utc_now_iso

EDITABLE = {"model", "fallback_model", "temperature", "top_p", "num_ctx", "instructions"}
_LIMITS = {"temperature": (0.0, 2.0), "top_p": (0.0, 1.0), "num_ctx": (512, 262144)}


def _empty(code: str) -> dict[str, Any]:
    return {"function": code, "model": None, "fallback_model": None, "temperature": None, "top_p": None,
            "num_ctx": None, "instructions": None, "last_test_at": None, "last_test_ok": None,
            "last_test_detail": None}


class AiProfileRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def get(self, code: str) -> dict[str, Any]:
        if code not in BY_CODE:
            raise KeyError(code)
        row = self._conn.execute("SELECT * FROM ai_function_profile WHERE function=?", (code,)).fetchone()
        if row is None:
            return _empty(code)
        out = _empty(code)
        for k in out:
            out[k] = row[k]
        out["last_test_ok"] = None if row["last_test_ok"] is None else bool(row["last_test_ok"])
        return out

    def all(self) -> dict[str, dict[str, Any]]:
        return {code: self.get(code) for code in BY_CODE}

    def update(self, code: str, changes: dict[str, Any]) -> dict[str, Any]:
        if code not in BY_CODE:
            raise KeyError(code)
        clean: dict[str, Any] = {}
        for k, v in changes.items():
            if k not in EDITABLE:
                raise ValueError(f"campo desconhecido: {k}")
            if v in ("", None):
                clean[k] = None
            elif k in _LIMITS:
                lo, hi = _LIMITS[k]
                num = int(v) if k == "num_ctx" else float(v)
                if not lo <= num <= hi:
                    raise ValueError(f"{k} deve ficar entre {lo} e {hi}")
                clean[k] = num
            else:
                clean[k] = str(v).strip()[:8000] or None
        now = utc_now_iso()
        with transaction(self._conn):
            self._conn.execute(
                "INSERT INTO ai_function_profile(function, updated_at) VALUES (?, ?) "
                "ON CONFLICT(function) DO NOTHING", (code, now))
            for k, v in clean.items():
                self._conn.execute(f"UPDATE ai_function_profile SET {k}=?, updated_at=? WHERE function=?",
                                   (v, now, code))
        return self.get(code)

    def reset(self, code: str) -> dict[str, Any]:
        if code not in BY_CODE:
            raise KeyError(code)
        with transaction(self._conn):
            self._conn.execute("DELETE FROM ai_function_profile WHERE function=?", (code,))
        return self.get(code)

    def record_test(self, code: str, ok: bool, detail: str) -> None:
        now = utc_now_iso()
        with transaction(self._conn):
            self._conn.execute(
                "INSERT INTO ai_function_profile(function, updated_at) VALUES (?, ?) "
                "ON CONFLICT(function) DO NOTHING", (code, now))
            self._conn.execute(
                "UPDATE ai_function_profile SET last_test_at=?, last_test_ok=?, last_test_detail=? "
                "WHERE function=?", (now, int(ok), detail[:500], code))
