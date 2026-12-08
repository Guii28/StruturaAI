"""Modelos de transcrição: onde ficam no computador e como saber se estão instalados.

Nada aqui baixa coisa alguma: o download só acontece em `download.py`, executado pelo usuário.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class WhisperModelInfo:
    size: str
    download_mb: int  # aproximado, informado antes do download

    @property
    def repo(self) -> str:
        return f"Systran/faster-whisper-{self.size}"


MODELS = {m.size: m for m in (
    WhisperModelInfo("base", 145),
    WhisperModelInfo("small", 485),
    WhisperModelInfo("medium", 1500),
)}


def model_dir(data_root: Path, size: str) -> Path:
    return data_root / "models" / f"faster-whisper-{size}"


def is_installed(directory: Path) -> bool:
    required = ("model.bin", "config.json", "tokenizer.json")
    return (all((directory / name).is_file() for name in required)
            and any(directory.glob("vocabulary.*")))


def install_command(size: str) -> str:
    return f"uv run python -m struturaai.core.voice.download {size}"
