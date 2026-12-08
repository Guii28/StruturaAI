"""Regras de arquivo: quais pastas podem ser autorizadas e a varredura segura.

Nada fora de uma pasta autorizada é lido: cada arquivo é resolvido (links simbólicos e junções
incluídos) e precisa continuar dentro da pasta.
"""

from __future__ import annotations

import fnmatch
import hashlib
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path

from struturaai.core.documents.extract import SUPPORTED_EXTS

SKIP_DIRS = {"node_modules", "__pycache__", "venv", ".venv", "$recycle.bin", "system volume information", "appdata"}
MAX_FILES_PER_ROOT = 20_000


def path_key(path: str | Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def is_within(path: str | Path, root: str | Path) -> bool:
    p, r = path_key(path), path_key(root)
    return p == r or p.startswith(r.rstrip("\\/") + os.sep)


def check_new_root(raw: str, data_dir: Path) -> Path:
    """Pasta escolhida pelo usuário, resolvida. ValueError com a explicação se não puder ser usada."""
    if not raw or not raw.strip():
        raise ValueError("Escolha uma pasta.")
    p = Path(raw.strip().strip('"'))
    if not p.is_absolute():
        raise ValueError("Informe o caminho completo da pasta.")
    try:
        p = p.resolve(strict=True)
    except OSError as exc:
        raise ValueError("Essa pasta não existe ou não está acessível.") from exc
    if not p.is_dir():
        raise ValueError("Isso não é uma pasta.")
    if p.parent == p:
        raise ValueError("Escolha uma pasta específica, não um disco inteiro.")
    # comparação com caminhos resolvidos (junções, nomes curtos 8.3), como o da pasta escolhida
    data_dir = Path(os.path.realpath(data_dir))
    if is_within(os.path.realpath(Path.home()), p):
        raise ValueError("Escolha uma pasta específica (por exemplo, Documentos), não a pasta inteira do usuário.")
    blocked = [os.environ.get(v) for v in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData")]
    for b in filter(None, blocked):
        if is_within(p, b):
            raise ValueError("Pastas do sistema e de programas não podem ser autorizadas.")
    if is_within(p, data_dir) or is_within(data_dir, p):
        raise ValueError("A pasta de dados do StruturaAI não pode ser autorizada.")
    return p


@dataclass(frozen=True)
class FileInfo:
    path: str
    size: int
    mtime: float


@dataclass
class ScanResult:
    files: list[FileInfo] = field(default_factory=list)
    unreadable_dirs: list[str] = field(default_factory=list)
    truncated: bool = False


def _hidden(entry: os.DirEntry) -> bool:
    if entry.name.startswith((".", "~$")):
        return True
    attrs = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
    return bool(attrs & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM))


def scan(root: str, recursive: bool = True, exclude_globs: list[str] | None = None) -> ScanResult:
    """Lista os arquivos suportados. Não segue links nem junções de pasta."""
    out = ScanResult()
    excludes = [g.lower() for g in exclude_globs or []]
    root_real = os.path.realpath(root)
    if not os.path.isdir(root_real):
        raise FileNotFoundError(root)
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            entries = sorted(os.scandir(current), key=lambda e: e.name.lower())
        except OSError:
            if current == root:
                raise
            out.unreadable_dirs.append(current)
            continue
        for entry in entries:
            try:
                rel = os.path.relpath(entry.path, root).replace("\\", "/").lower()
                if _hidden(entry) or any(fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(entry.name.lower(), g)
                                         for g in excludes):
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if recursive and entry.name.lower() not in SKIP_DIRS and not os.path.isjunction(entry.path):
                        stack.append(entry.path)
                    continue
                if Path(entry.name).suffix.lower() not in SUPPORTED_EXTS:
                    continue
                if not is_within(os.path.realpath(entry.path), root_real):
                    continue
                st = entry.stat()
                out.files.append(FileInfo(entry.path, st.st_size, st.st_mtime))
            except OSError:
                continue
            if len(out.files) >= MAX_FILES_PER_ROOT:
                out.truncated = True
                return out
    return out


def sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()
