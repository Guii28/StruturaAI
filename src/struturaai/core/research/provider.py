"""Contrato do provedor de pesquisa.

Nenhum provedor está incluído ainda (a escolha é do usuário). Um provedor novo implementa
`SearchProvider` e entra em `PROVIDERS`; credenciais, quando houver, vêm do Cofre do Windows.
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


PROVIDERS: dict[str, SearchProvider] = {}
