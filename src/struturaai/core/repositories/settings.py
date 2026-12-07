from __future__ import annotations

import sqlite3
from typing import Any

import orjson

from struturaai.core.db.connection import transaction
from struturaai.core.settings_schema import KNOWN_KEYS, defaults, validate_value
from struturaai.shared.timeutil import utc_now_iso


class SettingsRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def get_all(self) -> dict[str, Any]:
        values = defaults()
        for row in self._conn.execute("SELECT key, value FROM setting"):
            if row["key"] in KNOWN_KEYS:
                values[row["key"]] = orjson.loads(row["value"])
        return values

    def get(self, key: str) -> Any:
        return self.get_all()[key]

    def set_many(self, changes: dict[str, Any]) -> dict[str, Any]:
        """Valida tudo antes de gravar; grava tudo numa única transação."""
        validated = {k: validate_value(k, v) for k, v in changes.items()}
        now = utc_now_iso()
        with transaction(self._conn):
            for k, v in validated.items():
                self._conn.execute(
                    "INSERT INTO setting(key, value, updated_at) VALUES (?,?,?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                    (k, orjson.dumps(v).decode(), now),
                )
        return validated
