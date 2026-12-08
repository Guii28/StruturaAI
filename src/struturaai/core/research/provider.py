"""Contrato do provedor de pesquisa.

Um provedor implementa `SearchProvider` e é registrado em `service.default_providers` (hoje só o
DuckDuckGo; um SearXNG local pode entrar do mesmo jeito). Credenciais, quando houver, vêm do
Cofre do Windows.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class SearchError(Exception):
    """Falha esperada da pesquisa; a mensagem pode ser mostrada ao usuário."""


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    snippet: str = ""


class SearchProvider(Protocol):
    code: str
    label: str

    def configured(self) -> bool:
        """True quando há tudo o que o provedor precisa (chave, endereço)."""
        ...

    async def search(self, query: str, limit: int) -> list[SearchResult]: ...
