import sqlite3

import pytest

from struturaai.core.db.backup import create_backup, list_backups, restore_backup, rotate_backups
from struturaai.core.db.connection import open_database, transaction
from struturaai.core.db.migrate import Migration, MigrationError, current_version, discover, migrate


def test_migracoes_aplicam_e_sao_idempotentes(tmp_path):
    conn = open_database(tmp_path / "db.sqlite")
    assert migrate(conn, tmp_path / "bk") == [m.version for m in discover()]
    assert migrate(conn, tmp_path / "bk") == []
    assert current_version(conn) == discover()[-1].version
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"node", "edge", "conversation", "message", "setting", "operation", "change_log"} <= tables
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_migracao_alterada_e_recusada(tmp_path):
    conn = open_database(tmp_path / "db.sqlite")
    ms = [Migration(1, "a", "CREATE TABLE a(x);")]
    migrate(conn, None, ms)
    with pytest.raises(MigrationError):
        migrate(conn, None, [Migration(1, "a", "CREATE TABLE a(y);")])


def test_backup_antes_de_migracao_em_banco_com_dados(tmp_path):
    conn = open_database(tmp_path / "db.sqlite")
    migrate(conn, tmp_path / "bk", [Migration(1, "a", "CREATE TABLE a(x);")])
    conn.execute("INSERT INTO a VALUES (1)")
    migrate(conn, tmp_path / "bk", [Migration(1, "a", "CREATE TABLE a(x);"),
                                     Migration(2, "b", "CREATE TABLE b(y);")])
    bks = list_backups(tmp_path / "bk")
    assert len(bks) == 1 and bks[0].reason == "pre-migracao"


def test_migracao_com_erro_nao_deixa_lixo(tmp_path):
    conn = open_database(tmp_path / "db.sqlite")
    with pytest.raises(MigrationError):
        migrate(conn, None, [Migration(1, "a", "CREATE TABLE a(x); INSERT INTO nao_existe VALUES (1);")])
    assert current_version(conn) == 0
    assert conn.execute("SELECT name FROM sqlite_master WHERE name='a'").fetchone() is None


def test_transacao_desfaz_em_erro(tmp_path):
    conn = open_database(tmp_path / "db.sqlite")
    conn.execute("CREATE TABLE t(x)")
    with pytest.raises(RuntimeError), transaction(conn):
        conn.execute("INSERT INTO t VALUES (1)")
        raise RuntimeError("falha")
    assert conn.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 0


def test_backup_rotacao_e_restauracao(tmp_path):
    db = tmp_path / "db.sqlite"
    conn = open_database(db)
    conn.execute("CREATE TABLE t(x)")
    conn.execute("INSERT INTO t VALUES ('original')")
    first = create_backup(conn, tmp_path / "bk", "auto")
    for _ in range(4):
        create_backup(conn, tmp_path / "bk", "auto")
    removed = rotate_backups(tmp_path / "bk", "auto", keep=2)
    assert len(removed) == 3 and not first.path.exists()
    keep = list_backups(tmp_path / "bk")[0]
    conn.execute("UPDATE t SET x='alterado'")
    conn.close()
    restore_backup(db, keep.path)
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT x FROM t").fetchone()[0] == "original"
