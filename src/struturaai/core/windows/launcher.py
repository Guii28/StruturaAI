"""Efeitos no sistema (abrir arquivo e site). Fica separado para os testes nunca abrirem nada de verdade."""

from __future__ import annotations

import os
import webbrowser


class Launcher:
    def startfile(self, path: str) -> None:
        opener = getattr(os, "startfile", None)
        if opener is None:
            raise OSError("Abrir arquivos só é suportado no Windows.")
        opener(path)

    def open_url(self, url: str) -> bool:
        return bool(webbrowser.open(url, new=2))
