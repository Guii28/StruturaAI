"""Conexão SQLite do Core (único processo que escreve no banco)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


def open_database(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    # autocommit=True: o modo legado de transações implícitas do sqlite3 é desligado;
    # as transações são abertas explicitamente por transaction().
    conn = sqlite3.connect(str(path), autocommit=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    load_vector_extension(conn)
    return conn


def load_vector_extension(conn: sqlite3.Connection) -> bool:
    """Carrega o sqlite-vec (busca vetorial). Sem ele, a busca semântica usa o modo exato em Python."""
    try:
        import sqlite_vec

        conn.enable_load_extension(True)
        try:
            sqlite_vec.load(conn)
        finally:
            conn.enable_load_extension(False)
        return True
    except Exception:  # noqa: BLE001
        return False


_savepoint_seq = 0


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """BEGIN IMMEDIATE ... COMMIT, com ROLLBACK em qualquer erro.

    Dentro de outra transação vira um SAVEPOINT: operações compostas (ex.: gravar o que a IA
    extraiu de uma mensagem) ficam atômicas mesmo chamando métodos que abrem transação própria.
    """
    global _savepoint_seq
    if conn.in_transaction:
        _savepoint_seq += 1
        name = f"sp{_savepoint_seq}"
        conn.execute(f"SAVEPOINT {name}")
        try:
            yield conn
        except BaseException:
            conn.execute(f"ROLLBACK TO {name}")
            conn.execute(f"RELEASE {name}")
            raise
        else:
            conn.execute(f"RELEASE {name}")
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")
