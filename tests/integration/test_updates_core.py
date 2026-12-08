"""Atualizador com banco SQLite real e pastas reais (DataPaths em tmp_path); rede e instalador simulados."""

from __future__ import annotations

import asyncio
import sqlite3

import orjson
from unit.test_updates import FakeFetcher, make_key, make_manifest

from struturaai.core.db.backup import create_backup
from struturaai.core.db.connection import open_database
from struturaai.core.db.migrate import migrate
from struturaai.core.events import EventBus
from struturaai.core.repositories.settings import SettingsRepository
from struturaai.core.updates.service import UpdateService
from struturaai.shared.paths import DataPaths


def test_atualizacao_completa_com_backup_real_e_dados_intactos(tmp_path):
    paths = DataPaths(tmp_path / "StruturaAI").ensure()
    conn = open_database(paths.database)
    migrate(conn, paths.backups)
    settings = SettingsRepository(conn)
    settings.set_many({"update.manifest_url": "https://exemplo.com/manifest.json", "general.user_name": "Ana"})
    key, pub = make_key()
    manifest = make_manifest(key)
    launched: list[list[str]] = []
    bus = EventBus()
    events: list[str] = []
    bus.subscribe(lambda seq, name, d: events.append(name))
    before = {p.relative_to(paths.root) for p in paths.root.rglob("*") if p.is_file()}

    svc = UpdateService(settings, paths, bus, "0.1.0",
                        lambda reason: create_backup(conn, paths.backups, reason),
                        public_key=pub, fetcher=FakeFetcher(manifest), launcher=launched.append)

    async def go():
        assert (await svc.check())["available"] is True
        await svc.download()
        return await svc.install()

    assert asyncio.run(go())["installing"] is True
    assert launched and launched[0][0].endswith("StruturaAI-Setup-0.2.0.exe")
    assert "update.installing" in events

    # o backup antes da atualização existe, está íntegro e contém os dados
    backups = list(paths.backups.glob("*-pre-atualizacao.db"))
    assert len(backups) == 1
    bk = sqlite3.connect(str(backups[0]))
    try:
        assert bk.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        row = bk.execute("SELECT value FROM setting WHERE key='general.user_name'").fetchone()
        assert orjson.loads(row[0]) == "Ana"
    finally:
        bk.close()

    # o app só criou arquivos no backup e no cache/updates; os dados do usuário não foram tocados
    after = {p.relative_to(paths.root) for p in paths.root.rglob("*") if p.is_file()}
    new = {p for p in after - before}
    assert all(p.parts[0] in ("backups", "cache") for p in new)
    assert settings.get("general.user_name") == "Ana"
    conn.close()
