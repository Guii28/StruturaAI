"""Validação de caminhos para ações em arquivos.

Tudo o que a IA toca precisa estar dentro de uma pasta autorizada pelo usuário. O caminho é resolvido
de verdade (links simbólicos e junções incluídos) antes da comparação, então um atalho que aponta para
fora da pasta é recusado.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Sequence
from pathlib import Path

from struturaai.core.ai.tools.base import ToolError

RootsProvider = Callable[[], Sequence[str]]

# Tipos que executam código ou abrem outro destino: nunca são abertos nem criados pela IA.
BLOCKED_EXTS = frozenset({
    ".lnk", ".exe", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".msi",
    ".msp", ".scr", ".com", ".pif", ".cpl", ".hta", ".jar", ".reg", ".dll", ".sys", ".gadget", ".application",
    ".appref-ms", ".url", ".msc", ".inf", ".ws", ".sh", ".py", ".pyw", ".apk", ".msix", ".msixbundle", ".appx",
    ".appxbundle", ".appinstaller", ".diagcab", ".settingcontent-ms", ".library-ms", ".search-ms", ".iso", ".img",
    ".vhd", ".vhdx", ".xll", ".scf", ".theme", ".themepack", ".website", ".mof", ".chm",
})
_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
_BAD_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def _real(p: str | Path) -> str:
    return os.path.normcase(os.path.realpath(str(p)))


def _inside(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("\\/") + os.sep)


def real_roots(roots: RootsProvider) -> list[str]:
    found = [_real(r) for r in roots() if r]
    if not found:
        raise ToolError("Nenhuma pasta foi autorizada ainda. Peça ao usuário para autorizar uma pasta na tela "
                        "Documentos.")
    return found


def resolve_inside(raw: str, roots: RootsProvider, *, must_exist: bool = True,
                   allow_root: bool = True) -> Path:
    """Caminho absoluto resolvido, garantido dentro de uma pasta autorizada. ToolError se não estiver."""
    text = (raw or "").strip().strip('"')
    if not text:
        raise ToolError("Informe o caminho completo.")
    p = Path(text)
    if not p.is_absolute():
        raise ToolError("Informe o caminho completo (começando pela letra do disco).")
    if ".." in p.parts:
        raise ToolError("O caminho não pode conter “..”.")
    real = _real(p)
    roots_real = real_roots(roots)
    hit = next((r for r in roots_real if _inside(real, r)), None)
    if hit is None:
        raise ToolError("Esse caminho está fora das pastas autorizadas.")
    if not allow_root and real == hit:
        raise ToolError("Não é possível alterar a própria pasta autorizada.")
    if must_exist and not os.path.lexists(p):
        raise ToolError("Esse arquivo ou pasta não existe.")
    return Path(os.path.realpath(str(p)))


def is_link(p: str | Path) -> bool:
    return os.path.islink(p) or os.path.isjunction(p)


def check_name(name: str) -> str:
    """Nome simples de arquivo ou pasta (sem separadores, sem nomes reservados do Windows)."""
    n = (name or "").strip()
    if not n or n in (".", "..") or _BAD_NAME.search(n):
        raise ToolError("Nome inválido: não use \\ / : * ? \" < > | nem deixe em branco.")
    if n.endswith((".", " ")):
        raise ToolError("O nome não pode terminar com ponto ou espaço.")
    if n.split(".")[0].lower() in _RESERVED:
        raise ToolError("Esse nome é reservado pelo Windows.")
    if len(n) > 150:
        raise ToolError("Nome longo demais.")
    return n


def check_not_executable(path: str | Path, what: str = "Esse tipo de arquivo") -> None:
    if Path(path).suffix.lower() in BLOCKED_EXTS:
        raise ToolError(f"{what} (executável, script ou atalho) não é permitido.")
