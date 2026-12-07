from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from fixtures.fake_ollama import FakeOllama  # noqa: E402


@pytest.fixture
def fake_ollama():
    f = FakeOllama().start()
    yield f
    f.stop()


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    d = tmp_path / "StruturaAI"
    monkeypatch.setenv("STRUTURAAI_DATA_DIR", str(d))
    return d
