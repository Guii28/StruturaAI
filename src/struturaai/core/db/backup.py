"""Backups do banco com a API de backup online do SQLite (consistente mesmo com o app aberto)."""

from __future__ import annotations

import logging
import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

log = logging.getLogger(__name__)

_NAME = re.compile(r"^struturaai-(\d{8}-\d{6})(?:-(\d+))?-"
                   r"(manual|auto|pre-migracao|pre-restauracao|pre-atualizacao)\.db$")


@dataclass(frozen=True)
class BackupInfo:
    path: Path
    reason: str
    created_at: datetime
    size: int
    seq: int = 0  # desempate entre backups criados no mesmo segundo

    def to_dict(self) -> dict:
        return {
            "path": str(self.path),
            "name": self.path.name,
            "reason": self.reason,
            "created_at": self.created_at.isoformat().replace("+00:00", "Z"),
            "size": self.size,
        }


class BackupError(Exception):
    pass


def create_backup(conn: sqlite3.Connection, backup_dir: Path, reason: str) -> BackupInfo:
    backup_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC)
    stamp = now.strftime("%Y%m%d-%H%M%S")
    target = backup_dir / f"struturaai-{stamp}-{reason}.db"
    n = 1
    while target.exists():
        target = backup_dir / f"struturaai-{stamp}-{n}-{reason}.db"
        n += 1
    tmp = target.with_suffix(".tmp")
    dest = sqlite3.connect(str(tmp))
    try:
        conn.backup(dest)
        ok = dest.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        dest.close()
    if ok != "ok":
        tmp.unlink(missing_ok=True)
        raise BackupError(f"verificação de integridade falhou: {ok}")
    tmp.replace(target)
    log.info("backup criado: %s (%s)", target.name, reason)
    return BackupInfo(target, reason, now, target.stat().st_size)


def list_backups(backup_dir: Path) -> list[BackupInfo]:
    items: list[BackupInfo] = []
    if not backup_dir.is_dir():
        return items
    for f in backup_dir.iterdir():
        m = _NAME.match(f.name)
        if not m:
            continue
        created = datetime.strptime(m.group(1), "%Y%m%d-%H%M%S").replace(tzinfo=UTC)
        items.append(BackupInfo(f, m.group(3), created, f.stat().st_size, int(m.group(2) or 0)))
    items.sort(key=lambda b: (b.created_at, b.seq), reverse=True)
    return items


def rotate_backups(backup_dir: Path, reason: str, keep: int) -> list[Path]:
    """Mantém os `keep` backups mais recentes de um motivo; apaga os mais antigos."""
    removed: list[Path] = []
    same = [b for b in list_backups(backup_dir) if b.reason == reason]
    for old in same[keep:]:
        old.path.unlink(missing_ok=True)
        removed.append(old.path)
    return removed


def restore_backup(db_path: Path, backup_path: Path) -> None:
    """Restaura um backup sobre o banco. O Core deve estar com o banco FECHADO."""
    src = sqlite3.connect(str(backup_path))
    try:
        if src.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise BackupError("o backup escolhido está corrompido")
        for suffix in ("-wal", "-shm"):
            Path(str(db_path) + suffix).unlink(missing_ok=True)
        dest = sqlite3.connect(str(db_path))
        try:
            src.backup(dest)
        finally:
            dest.close()
    finally:
        src.close()
