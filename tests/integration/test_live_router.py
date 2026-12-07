"""Conjunto dourado do roteador com o Ollama real (marcador `live`).

Mede a taxa de acerto da escolha de função em 40 frases em português, com o modelo da função
Organização (por padrão, o modelo padrão). Meta: pelo menos 80%.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import httpx
import pytest
from tests_helpers import Core

pytestmark = pytest.mark.live
GOLDEN = Path(__file__).parent.parent / "golden" / "roteamento_ptbr.jsonl"
URL = os.environ.get("STRUTURAAI_LIVE_OLLAMA", "http://127.0.0.1:11434")
MODEL = os.environ.get("STRUTURAAI_LIVE_ROUTER_MODEL", "qwen3.5:4b")
TARGET = 0.80


def test_conjunto_dourado_do_roteador(tmp_path):
    try:
        names = [m["name"] for m in httpx.get(f"{URL}/api/tags", timeout=5).json()["models"]]
    except httpx.HTTPError:
        pytest.skip("Ollama não está rodando")
    if MODEL not in names:
        pytest.skip(f"modelo {MODEL} não instalado")
    core = Core(tmp_path / "dados")
    try:
        core.call("settings.set", {"values": {"ollama.base_url": URL, "ollama.default_model": MODEL}})
        deadline = time.monotonic() + 20
        while core.call("ollama.status")["status"]["state"] != "connected" and time.monotonic() < deadline:
            time.sleep(0.2)
        cases = [json.loads(line) for line in GOLDEN.read_text(encoding="utf-8").splitlines() if line.strip()]
        hits, misses, times = 0, [], []
        for case in cases:
            d = core.call("ai.route", {"text": case["text"]}, timeout=120)
            times.append(d["duration_ms"])
            if d["function"] in case["expected"]:
                hits += 1
            else:
                misses.append((case["text"], case["expected"], d["function"], d["reason"]))
        rate = hits / len(cases)
        report = [f"modelo {MODEL}: {hits}/{len(cases)} = {rate:.0%}; mediana {sorted(times)[len(times) // 2]} ms"]
        report += [f"  x {t!r}: esperado {e}, veio {g} {r}" for t, e, g, r in misses]
        print("\n".join(report))
        (tmp_path.parent / "roteador-relatorio.txt").write_text("\n".join(report), encoding="utf-8")
        assert rate >= TARGET, "\n".join(report)
    finally:
        core.stop()
