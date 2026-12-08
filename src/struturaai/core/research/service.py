"""Serviço de pesquisa na internet.

Desligado por padrão. A consulta só sai do computador pela ferramenta `pesquisar_internet`, que
passa pela central de permissões (padrão: Confirmar, mostrando o texto que será enviado).
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from struturaai.core.documents.sources import SourceLog
from struturaai.core.memory.service import MemoryService
from struturaai.core.repositories.settings import SettingsRepository
from struturaai.core.research.duckduckgo import DuckDuckGo
from struturaai.core.research.provider import SearchError, SearchProvider
from struturaai.core.research.reader import read_page

PAGE_CHARS = 2500
PAGES_READ = 3

Reader = Callable[[str], Awaitable[str]]


def default_providers() -> dict[str, SearchProvider]:
    return {p.code: p for p in (DuckDuckGo(),)}


class ResearchService:
    def __init__(self, settings: SettingsRepository, memory: MemoryService, sources: SourceLog,
                 providers: dict[str, SearchProvider] | None = None, reader: Reader = read_page) -> None:
        self.settings = settings
        self.memory = memory
        self.sources = sources
        self.providers = default_providers() if providers is None else providers
        self._reader = reader

    def provider(self) -> SearchProvider | None:
        p = self.providers.get(self.settings.get_all()["research.provider"])
        return p if p is not None and p.configured() else None

    def available(self) -> bool:
        return bool(self.settings.get_all()["research.enabled"]) and self.provider() is not None

    def status(self) -> dict[str, Any]:
        return {"enabled": self.settings.get_all()["research.enabled"], "available": self.available(),
                "providers": [{"code": c, "label": p.label, "configured": p.configured()}
                              for c, p in self.providers.items()]}

    async def search(self, query: str, message_id: str | None = None) -> list[dict[str, Any]]:
        provider = self.provider()
        if not self.settings.get_all()["research.enabled"] or provider is None:
            raise SearchError("A pesquisa na internet está desligada ou sem provedor configurado.")
        results = await provider.search(query, self.settings.get_all()["research.max_results"])
        pages = await asyncio.gather(*(self._reader(r.url) for r in results[:PAGES_READ]))
        out = []
        for i, r in enumerate(results):
            text = pages[i][:PAGE_CHARS] if i < len(pages) else ""
            ref = self.sources.add(message_id, "W", {
                "key": r.url, "id": "", "url": r.url, "type": "web", "type_label": "Internet",
                "label": r.title or r.url, "text": r.url, "deleted": False})
            out.append({"referencia": ref, "titulo": r.title, "url": r.url, "resumo": r.snippet, "conteudo": text})
        return out

    def save(self, title: str, url: str, summary: str, *, actor: str) -> dict[str, Any]:
        """Guarda o resultado na memória como anotação, com o endereço de origem."""
        text = f"Pesquisa: {title.strip()} — {summary.strip()} (fonte: {url.strip()})"
        item = self.memory.store.create_memory("note", text, subject_id=None, actor=actor, confidence=1.0)
        self.memory.changed("created")
        self.memory.jobs.wake()
        return item
