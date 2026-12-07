"""Executor de migrações numeradas (NNNN_nome.sql).

- Cada migração roda numa transação e fica registrada em schema_migration com checksum.
- Antes de aplicar migrações num banco que já tem dados, um backup "pre-migracao" é criado.
- Uma migração já aplicada cujo arquivo mudou é um erro (nunca se edita migração publicada).
"""

from __future__ import annotations

import hashlib
import logging
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from struturaai.core.db.backup import create_backup
from struturaai.shared.timeutil import utc_now_iso

log = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_FILE = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")


class MigrationError(Exception):
    pass


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    sql: str

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.sql.encode("utf-8")).hexdigest()


def discover(directory: Path = MIGRATIONS_DIR) -> list[Migration]:
    found: list[Migration] = []
    for f in sorted(directory.glob("*.sql")):
        m = _FILE.match(f.name)
        if not m:
            raise MigrationError(f"nome de migração inválido: {f.name}")
        found.append(Migration(int(m.group(1)), m.group(2), f.read_text(encoding="utf-8")))
    versions = [m.version for m in found]
    if versions != sorted(set(versions)):
        raise MigrationError("versões de migração duplicadas")
    return found


def _ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migration ("
        " version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL, checksum TEXT NOT NULL)"
    )


def current_version(conn: sqlite3.Connection) -> int:
    _ensure_table(conn)
    row = conn.execute("SELECT MAX(version) FROM schema_migration").fetchone()
    return row[0] or 0


def migrate(conn: sqlite3.Connection, backup_dir: Path | None,
            migrations: list[Migration] | None = None) -> list[int]:
    migrations = migrations if migrations is not None else discover()
    _ensure_table(conn)
    applied = {r[0]: r[1] for r in conn.execute("SELECT version, checksum FROM schema_migration")}
    for m in migrations:
        if m.version in applied and applied[m.version] != m.checksum:
            raise MigrationError(f"a migração {m.version:04d} foi alterada depois de aplicada")
    pending = [m for m in migrations if m.version not in applied]
    if not pending:
        return []
    if applied and backup_dir is not None:
        create_backup(conn, backup_dir, "pre-migracao")
    done: list[int] = []
    for m in pending:
        log.info("aplicando migração %04d_%s", m.version, m.name)
        conn.execute("BEGIN IMMEDIATE")
        try:
            for statement in _split_sql(m.sql):
                conn.execute(statement)
            conn.execute(
                "INSERT INTO schema_migration(version, name, applied_at, checksum) VALUES (?,?,?,?)",
                (m.version, m.name, utc_now_iso(), m.checksum),
            )
            conn.execute("COMMIT")
        except Exception as exc:
            conn.execute("ROLLBACK")
            raise MigrationError(f"falha na migração {m.version:04d}: {exc}") from exc
        done.append(m.version)
    return done


def _split_sql(sql: str) -> list[str]:
    """Divide o script em comandos completos (respeita BEGIN...END de triggers)."""
    statements: list[str] = []
    buf = ""
    for line in sql.splitlines(keepends=True):
        stripped = line.strip()
        if stripped.startswith("--") and not buf.strip():
            continue
        buf += line
        if sqlite3.complete_statement(buf):
            if buf.strip():
                statements.append(buf.strip())
            buf = ""
    if buf.strip():
        raise MigrationError("comando SQL incompleto no fim da migração")
    return statements
