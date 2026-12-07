"""Copia os logotipos oficiais (capacete) para dentro do pacote e gera os formatos derivados.

Regras da marca (docs/02-IDENTIDADE-VISUAL-LOGOS.md):
- A pasta "LOGOS STRUTURA AI/capacete" é a fonte oficial e NUNCA é alterada.
- Os arquivos derivados (.ico e PNGs em tamanhos fixos) são apenas renderizações
  dos SVG oficiais: sem mudar desenho, cor ou proporção.

Uso:  uv run python scripts/build_brand_assets.py
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "LOGOS STRUTURA AI" / "capacete"
DEST = ROOT / "src" / "struturaai" / "ui" / "assets" / "brand"
GENERATED = DEST / "generated"

ICO_SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]

# variante oficial -> nome do .ico gerado
ICONS = {
    "02-com-fundo/strutura-ai_capacete_com-fundo_quadrado-marinho.svg": "app.ico",
    "04-estados/strutura-ai_capacete_estado-repouso_circulo.svg": "tray-repouso.ico",
    "04-estados/strutura-ai_capacete_estado-trabalhando_circulo.svg": "tray-trabalhando.ico",
    "04-estados/strutura-ai_capacete_estado-esperando_circulo.svg": "tray-esperando.ico",
    "04-estados/strutura-ai_capacete_estado-concluido_circulo.svg": "tray-concluido.ico",
    "04-estados/strutura-ai_capacete_estado-bloqueado_circulo.svg": "tray-bloqueado.ico",
}


def render_svg(svg: Path, size: int) -> Image.Image:
    renderer = QSvgRenderer(str(svg))
    if not renderer.isValid():
        raise RuntimeError(f"SVG inválido: {svg}")
    vb = renderer.viewBoxF()
    image = QImage(size, size, QImage.Format.Format_RGBA8888)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    # Preserva a proporção do viewBox, centralizado.
    scale = min(size / vb.width(), size / vb.height())
    w, h = vb.width() * scale, vb.height() * scale
    renderer.render(painter, QRectF((size - w) / 2, (size - h) / 2, w, h))
    painter.end()
    ptr = image.constBits()
    return Image.frombuffer("RGBA", (size, size), bytes(ptr), "raw", "RGBA", 0, 1)


def main() -> int:
    if not SOURCE.is_dir():
        print(f"Pasta oficial não encontrada: {SOURCE}", file=sys.stderr)
        return 1
    _app = QGuiApplication.instance() or QGuiApplication(sys.argv)

    # 1) Cópia fiel dos SVG/PNG oficiais.
    if DEST.exists():
        for child in DEST.iterdir():
            if child.name != "generated":
                shutil.rmtree(child) if child.is_dir() else child.unlink()
    for file in SOURCE.rglob("*"):
        if file.is_file() and file.suffix.lower() in {".svg", ".png"}:
            target = DEST / file.relative_to(SOURCE)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(file, target)

    # 2) Formatos derivados (renderizações dos SVG oficiais).
    GENERATED.mkdir(parents=True, exist_ok=True)
    for rel, ico_name in ICONS.items():
        svg = SOURCE / rel
        frames = [render_svg(svg, s) for s in ICO_SIZES]
        largest = frames[-1]
        largest.save(GENERATED / ico_name, format="ICO", sizes=[(s, s) for s in ICO_SIZES],
                      append_images=frames[:-1])
        print(f"gerado {ico_name}")
    preview = Image.new("RGBA", (sum(ICO_SIZES[:6]) + 70, 80), (245, 247, 250, 255))
    x = 10
    for s in ICO_SIZES[:6]:
        preview.alpha_composite(render_svg(SOURCE / list(ICONS)[0], s), (x, 10))
        x += s + 10
    preview.save(GENERATED / "preview-tamanhos-pequenos.png")
    print("ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
