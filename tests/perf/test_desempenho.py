"""Metas de desempenho do plano (§10): busca global < 200 ms com 100 mil registros.

Roda com `uv run pytest -m perf`. Fica fora da suíte normal porque monta um banco grande.
"""

from __future__ import annotations

import random
import time

import pytest

from struturaai.core.db.connection import open_database
from struturaai.core.db.migrate import migrate
from struturaai.core.overview import OverviewService

pytestmark = pytest.mark.perf

WORDS = ("reunião orçamento clínica sorriso vídeo campanha contrato site logo entrega cliente padaria "
         "relatório imposto viagem consulta dentista projeto fornecedor marketing instagram roteiro").split()
TYPES = ("person", "organization", "project", "task", "event", "content", "memory", "topic")


@pytest.fixture(scope="module")
def big_db(tmp_path_factory):
    conn = open_database(tmp_path_factory.mktemp("perf") / "db.sqlite")
    migrate(conn, None)
    rnd = random.Random(7)
    now = "2026-12-08T00:00:00Z"
    with conn:
        for i in range(100_000):
            nid = f"n{i:06d}"
            title = " ".join(rnd.choice(WORDS) for _ in range(3)) + f" {i}"
            body = " ".join(rnd.choice(WORDS) for _ in range(20))
            conn.execute("INSERT INTO node(id, type, title, summary, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                         (nid, TYPES[i % len(TYPES)], title, body, now, now))
            conn.execute("INSERT INTO fts_node(node_id, title, aliases, body) VALUES (?,?,?,?)", (nid, title, "", body))
    return conn


def test_busca_global_com_100_mil_registros(big_db):
    svc = OverviewService(big_db)
    svc.search("aquecimento")
    times = []
    for q in ("c", "cl", "cli", "clin", "clínica", "clínica sorriso", "orçamento padaria", "roteiro instagram 42"):
        started = time.perf_counter()
        res = svc.search(q, limit=30)
        times.append(time.perf_counter() - started)
        assert q.strip().startswith(("c", "o", "r")) and isinstance(res["items"], list)
    worst = max(times)
    print(f"pior consulta: {worst * 1000:.0f} ms; média {sum(times) / len(times) * 1000:.0f} ms")
    assert worst < 0.2
