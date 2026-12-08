"""Programas que a IA pode abrir: atalhos do Menu Iniciar e uma lista curta de itens do Windows.

Nunca se aceita caminho nem argumento: o nome do usuário só escolhe entre itens já conhecidos.
"""

from __future__ import annotations

import difflib
import os
import unicodedata
from dataclasses import dataclass
from pathlib import Path

# nome mostrado -> comando fixo do Windows
BUILTINS: dict[str, str] = {
    "Bloco de Notas": "notepad.exe",
    "Calculadora": "calc.exe",
    "Explorador de Arquivos": "explorer.exe",
    "Paint": "mspaint.exe",
}
_ALIASES = {"notepad": "Bloco de Notas", "calc": "Calculadora", "calculator": "Calculadora",
            "explorer": "Explorador de Arquivos", "explorador": "Explorador de Arquivos",
            "mspaint": "Paint"}
_SKIP_WORDS = ("uninstall", "desinstalar", "remover ", "readme", "leia-me", "documentation", "documentação")


@dataclass(frozen=True)
class Program:
    name: str
    target: str  # caminho do .lnk ou comando fixo


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return " ".join("".join(c for c in s if not unicodedata.combining(c)).replace("-", " ").split())


def start_menu_dirs() -> list[Path]:
    dirs = []
    for var in ("APPDATA", "PROGRAMDATA"):
        base = os.environ.get(var)
        if base:
            dirs.append(Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    return dirs


def installed_programs() -> list[Program]:
    found: dict[str, Program] = {}
    for d in start_menu_dirs():
        if not d.is_dir():
            continue
        for lnk in d.rglob("*.lnk"):
            if any(w in lnk.stem.lower() for w in _SKIP_WORDS):
                continue
            found.setdefault(_norm(lnk.stem), Program(lnk.stem, str(lnk)))
    for name, cmd in BUILTINS.items():
        found.setdefault(_norm(name), Program(name, cmd))
    return sorted(found.values(), key=lambda p: p.name.lower())


def resolve(query: str) -> tuple[Program | None, list[Program]]:
    """(programa, candidatos). Programa só vem quando há uma única escolha clara."""
    q = _norm(query)
    if not q:
        return None, []
    q = _norm(_ALIASES.get(q, query))
    programs = installed_programs()
    exact = [p for p in programs if _norm(p.name) == q]
    if exact:
        return exact[0], []
    contains = [p for p in programs if q in _norm(p.name) or all(w in _norm(p.name) for w in q.split())]
    if len(contains) == 1:
        return contains[0], []
    if contains:
        return None, contains[:6]
    names = {_norm(p.name): p for p in programs}
    close = difflib.get_close_matches(q, list(names), n=5, cutoff=0.75)
    if len(close) == 1:
        return names[close[0]], []
    return None, [names[c] for c in close]
