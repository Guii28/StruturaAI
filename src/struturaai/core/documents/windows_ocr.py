"""OCR nativo do Windows (Windows.Media.Ocr): local, gratuito e sem baixar modelo.

Usa os idiomas já instalados no Windows. As chamadas são bloqueantes e rodam numa thread própria:
o WinRT recusa espera bloqueante numa thread de interface (STA).
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from struturaai.core.documents.extract import ExtractError

log = logging.getLogger(__name__)

PDF_SCALE = 200 / 72      # páginas renderizadas a ~200 dpi


class WindowsOcr:
    def __init__(self, engine) -> None:
        self._engine = engine
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ocr")
        self.label = f"OCR do Windows ({engine.recognizer_language.language_tag})"

    def read_image(self, path: Path) -> str:
        return self._pool.submit(self._image, path).result()

    def read_pdf_page(self, path: Path, page_index: int) -> str:
        """Chamado por `extract` já com a trava do PDFium: não tentar travar de novo aqui."""
        return self._pool.submit(self._pdf_page, path, page_index).result()

    def _image(self, path: Path) -> str:
        from winrt.windows.graphics.imaging import (
            BitmapAlphaMode,
            BitmapDecoder,
            BitmapInterpolationMode,
            BitmapPixelFormat,
            BitmapTransform,
            ColorManagementMode,
            ExifOrientationMode,
        )
        from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream

        data = path.read_bytes()    # bytes: não mantém o arquivo travado
        stream = InMemoryRandomAccessStream()
        writer = DataWriter(stream)
        try:
            writer.write_bytes(data)
            writer.store_async().get()
            writer.detach_stream()
            stream.seek(0)
            decoder = BitmapDecoder.create_async(stream).get()

            transform = BitmapTransform()
            scale = self._fit(decoder.pixel_width, decoder.pixel_height)
            if scale < 1:
                transform.scaled_width = max(1, int(decoder.pixel_width * scale))
                transform.scaled_height = max(1, int(decoder.pixel_height * scale))
                transform.interpolation_mode = BitmapInterpolationMode.FANT
            bitmap = decoder.get_software_bitmap_transformed_async(
                BitmapPixelFormat.BGRA8, BitmapAlphaMode.PREMULTIPLIED, transform,
                ExifOrientationMode.RESPECT_EXIF_ORIENTATION, ColorManagementMode.DO_NOT_COLOR_MANAGE).get()
        except OSError as exc:
            raise ExtractError("imagem corrompida ou em formato que o Windows não lê") from exc
        return self._recognize(bitmap)

    def _pdf_page(self, path: Path, page_index: int) -> str:
        import pypdfium2 as pdfium
        import pypdfium2.raw as pdfium_c
        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.storage.streams import DataWriter

        pdf = pdfium.PdfDocument(path.read_bytes())
        try:
            page = pdf[page_index]
            width, height = page.get_size()
            scale = PDF_SCALE * min(1.0, self._fit(width * PDF_SCALE + 1, height * PDF_SCALE + 1))
            image = page.render(scale=scale, force_bitmap_format=pdfium_c.FPDFBitmap_BGRA)
            try:
                writer = DataWriter()
                writer.write_bytes(_packed(image))
                bitmap = SoftwareBitmap.create_copy_from_buffer(
                    writer.detach_buffer(), BitmapPixelFormat.BGRA8, image.width, image.height)
            finally:
                image.close()
                page.close()
        finally:
            pdf.close()
        return self._recognize(bitmap)

    def _fit(self, width: float, height: float) -> float:
        return min(1.0, type(self._engine).max_image_dimension / max(width, height, 1))

    def _recognize(self, bitmap) -> str:
        result = self._engine.recognize_async(bitmap).get()
        return "\n".join(line.text for line in result.lines)


def _packed(bitmap) -> bytes:
    """Pixels BGRA sem o preenchimento no fim de cada linha."""
    data, row = bytes(bitmap.buffer), bitmap.width * 4
    if bitmap.stride == row:
        return data
    return b"".join(data[y * bitmap.stride: y * bitmap.stride + row] for y in range(bitmap.height))


def create() -> WindowsOcr | None:
    """O motor para os idiomas do usuário, ou None se o Windows não oferecer OCR."""
    try:
        from winrt.windows.media.ocr import OcrEngine

        engine = OcrEngine.try_create_from_user_profile_languages()
    except Exception as exc:  # noqa: BLE001 - pacote ausente ou Windows sem o recurso
        log.info("OCR do Windows indisponível: %s", type(exc).__name__)
        return None
    return WindowsOcr(engine) if engine is not None else None
