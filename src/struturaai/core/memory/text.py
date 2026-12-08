"""Normalização de nomes e textos para comparação (sem acento, sem caixa, sem pontuação)."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

_STOP = {"de", "da", "do", "das", "dos", "e", "a", "o", "the"}


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFKD", (text or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^\w\s]", " ", t)
    return " ".join(t.split())


def tokens(text: str) -> list[str]:
    return [t for t in normalize(text).split() if t not in _STOP]


def name_similarity(a: str, b: str) -> float:
    """0..1. Considera nome completo e coincidência de tokens (\"Deivis\" ~ \"Deivis Souza\")."""
    na, nb = normalize(a), normalize(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    ratio = SequenceMatcher(None, na, nb).ratio()
    ta, tb = set(tokens(a)), set(tokens(b))
    if ta and tb:
        inter = len(ta & tb)
        containment = inter / min(len(ta), len(tb))
        if containment == 1.0:  # todos os tokens do nome menor aparecem no maior
            ratio = max(ratio, 0.86)
    return ratio


def fts_query(text: str, prefix: bool = True, op: str = "OR") -> str:
    """Consulta FTS5 segura a partir de texto livre."""
    toks = [t for t in tokens(text) if len(t) > 1][:12]
    if not toks:
        return ""
    if prefix:  # plural em português: "entregas" também acha "entrega", "informações" acha "informação"
        toks = [_singular(t) for t in toks]
    return f" {op} ".join(f'"{t}"*' if prefix else f'"{t}"' for t in toks)


def _singular(t: str) -> str:
    if len(t) < 5:
        return t
    for suffix in ("oes", "aes", "ais", "eis"):
        if t.endswith(suffix) and len(t) - 3 >= 3:
            return t[:-3]
    return t[:-1] if t.endswith("s") else t


def short_title(text: str, limit: int = 90) -> str:
    t = " ".join((text or "").split())
    return t if len(t) <= limit else t[: limit - 1].rstrip() + "…"
