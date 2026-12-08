"""Contrato do motor de OCR.

Nenhum motor está ligado ainda: a escolha depende do usuário. Sem motor, imagens e PDFs
digitalizados são listados com o estado "precisa de OCR" e podem ser achados pelo nome.
Um motor novo só precisa implementar `OcrEngine` e ser passado ao `DocumentService`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol


class OcrEngine(Protocol):
    label: str

    def read_image(self, path: Path) -> str:
        """Texto de uma imagem (chamado fora do laço do Core; pode demorar)."""
        ...

    def read_pdf_page(self, path: Path, page_index: int) -> str:
        """Texto de uma página de PDF sem camada de texto."""
        ...
