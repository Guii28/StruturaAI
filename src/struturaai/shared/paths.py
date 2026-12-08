r"""Locais de dados do usuário, separados dos arquivos do programa.

Padrão: %LOCALAPPDATA%\StruturaAI. A variável STRUTURAAI_DATA_DIR substitui o local
(usada em testes e para quem quiser mover os dados).
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path


def default_data_dir() -> Path:
    override = os.environ.get("STRUTURAAI_DATA_DIR")
    if override:
        return Path(override)
    return standard_data_dir()


def standard_data_dir() -> Path:
    r"""A pasta de dados de sempre (%LOCALAPPDATA%\StruturaAI), ignorando STRUTURAAI_DATA_DIR."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "StruturaAI"


@dataclass(frozen=True)
class DataPaths:
    root: Path

    @property
    def data(self) -> Path:
        return self.root / "data"

    @property
    def database(self) -> Path:
        return self.data / "struturaai.db"

    @property
    def files(self) -> Path:
        return self.root / "files"

    @property
    def backups(self) -> Path:
        return self.root / "backups"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    @property
    def cache(self) -> Path:
        return self.root / "cache"

    def ensure(self) -> DataPaths:
        for p in (self.data, self.files, self.backups, self.logs, self.cache):
            p.mkdir(parents=True, exist_ok=True)
        return self

    @classmethod
    def default(cls) -> DataPaths:
        return cls(default_data_dir())


def package_dir() -> Path:
    """Pasta do pacote struturaai (funciona também empacotado pelo PyInstaller)."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "struturaai"
    return Path(__file__).resolve().parents[1]
