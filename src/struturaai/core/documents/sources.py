"""Fontes de uma resposta que não são memórias (trechos de documentos e páginas da internet).

Cada fonte recebe uma referência curta ([D1], [W1]) que o modelo cita no texto. O chat recolhe a
lista no fim da resposta e a grava junto da mensagem.
"""

from __future__ import annotations

from typing import Any


class SourceLog:
    def __init__(self) -> None:
        self._by_message: dict[str, list[dict[str, Any]]] = {}

    def add(self, message_id: str | None, prefix: str, entry: dict[str, Any]) -> str:
        """Registra a fonte e devolve a referência ("D1"). A mesma fonte mantém a referência."""
        if not message_id:
            return ""
        items = self._by_message.setdefault(message_id, [])
        for it in items:
            if it["key"] == entry["key"]:
                return it["ref"]
        ref = f"{prefix}{1 + sum(1 for it in items if it['ref'].startswith(prefix))}"
        items.append({**entry, "ref": ref})
        return ref

    def list(self, message_id: str) -> list[dict[str, Any]]:
        return list(self._by_message.get(message_id, []))

    def take(self, message_id: str) -> list[dict[str, Any]]:
        return self._by_message.pop(message_id, [])
