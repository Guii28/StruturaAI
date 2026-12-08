"""Processo de voz simulado: mesmo protocolo do verdadeiro, sem modelo e sem faster-whisper.

O comportamento vem do arquivo `fake_voice.json` ao lado da gravação (pasta de cache do app):
{"text": "...", "delay": 0, "error": "", "crash_unless_cpu": false}
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from struturaai.core.voice.worker import serve


class FakeEngine:
    def transcribe(self, path: str, model_dir: str, device: str) -> dict:
        control = Path(path).parent / "fake_voice.json"
        cfg = json.loads(control.read_text(encoding="utf-8")) if control.is_file() else {}
        if cfg.get("crash_unless_cpu") and device != "cpu":
            os._exit(3)
        time.sleep(cfg.get("delay", 0))
        if cfg.get("error"):
            raise RuntimeError(cfg["error"])
        return {"text": cfg.get("text", "texto de teste da voz"), "device": "cpu"}


if __name__ == "__main__":
    serve(sys.stdin.buffer, sys.stdout.buffer, FakeEngine())
