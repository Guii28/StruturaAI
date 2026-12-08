"""Extração de texto por formato e divisão em trechos.

Tudo aqui é síncrono e sem acesso ao banco: o serviço chama em outra thread.
O conteúdo dos arquivos é dado não confiável; nada é executado (macros e fórmulas são ignoradas).
"""

from __future__ import annotations

import csv
import io
import re
import threading
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from struturaai.core.documents.ocr import OcrEngine

TEXT_EXTS = (".txt", ".md", ".markdown")
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp")
SUPPORTED_EXTS = (".pdf", ".docx", ".xlsx", ".xlsm", ".csv", ".tsv", *TEXT_EXTS, *IMAGE_EXTS)
TYPE_NAMES = {".pdf": "PDF", ".docx": "Word", ".xlsx": "Planilha", ".xlsm": "Planilha", ".csv": "CSV",
              ".tsv": "CSV", ".txt": "Texto", ".md": "Markdown", ".markdown": "Markdown"}

CHUNK_CHARS = 1200
CHUNK_OVERLAP = 150
MAX_PAGES = 1500
MAX_TEXT_CHARS = 2_000_000
MAX_UNZIPPED = 400 * 1024 * 1024
ROWS_PER_SEGMENT = 20

_pdf_lock = threading.Lock()   # o PDFium não aceita chamadas simultâneas


class ExtractError(Exception):
    """Arquivo ilegível (corrompido, protegido por senha, formato inesperado)."""


@dataclass
class Segment:
    text: str
    page: int | None = None
    location: str | None = None


@dataclass
class Extraction:
    segments: list[Segment] = field(default_factory=list)
    page_count: int | None = None
    needs_ocr: bool = False       # há conteúdo que só um OCR leria
    truncated: bool = False


@dataclass
class Chunk:
    text: str
    page_from: int | None
    page_to: int | None
    location: str | None


def type_name(ext: str) -> str:
    return TYPE_NAMES.get(ext, "Imagem" if ext in IMAGE_EXTS else ext.lstrip(".").upper())


def extract(path: Path, ocr: OcrEngine | None = None) -> Extraction:
    ext = path.suffix.lower()
    try:
        if ext == ".pdf":
            out = _pdf(path, ocr)
        elif ext == ".docx":
            out = _docx(path)
        elif ext in (".xlsx", ".xlsm"):
            out = _xlsx(path)
        elif ext in (".csv", ".tsv"):
            out = _csv(path)
        elif ext in TEXT_EXTS:
            out = _text(path, markdown=ext != ".txt")
        elif ext in IMAGE_EXTS:
            if ocr is None:
                return Extraction(needs_ocr=True)
            out = Extraction([Segment(ocr.read_image(path))])
        else:
            raise ExtractError("formato não suportado")
    except (ExtractError, OSError):
        raise
    except Exception as exc:  # noqa: BLE001 - as bibliotecas lançam tipos variados
        raise ExtractError(f"não foi possível ler o arquivo ({type(exc).__name__})") from exc
    return _limit(out)


def _limit(ex: Extraction) -> Extraction:
    total, kept = 0, []
    for s in ex.segments:
        s.text = _clean(s.text)
        if not s.text:
            continue
        if total >= MAX_TEXT_CHARS:
            ex.truncated = True
            break
        s.text = s.text[: MAX_TEXT_CHARS - total]
        total += len(s.text)
        kept.append(s)
    ex.segments = kept
    return ex


def _clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "").replace("￾", "")
    text = re.sub(r"[ \t ]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _pdf(path: Path, ocr: OcrEngine | None) -> Extraction:
    import pypdfium2 as pdfium

    ex = Extraction()
    with _pdf_lock:
        try:
            pdf = pdfium.PdfDocument(path.read_bytes())   # bytes: não mantém o arquivo travado
        except pdfium.PdfiumError as exc:
            msg = "PDF protegido por senha" if "password" in str(exc).lower() else "PDF corrompido ou ilegível"
            raise ExtractError(msg) from exc
        try:
            ex.page_count = len(pdf)
            ex.truncated = ex.page_count > MAX_PAGES
            for i in range(min(ex.page_count, MAX_PAGES)):
                page = pdf[i]
                textpage = page.get_textpage()
                text = textpage.get_text_bounded()
                textpage.close()
                page.close()
                if not text.strip():
                    if ocr is None:
                        ex.needs_ocr = True
                        continue
                    text = ocr.read_pdf_page(path, i)
                ex.segments.append(Segment(text, page=i + 1))
        finally:
            pdf.close()
    return ex


def _check_zip(path: Path) -> None:
    try:
        with zipfile.ZipFile(path) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
                raise ExtractError("arquivo compactado grande demais")
    except zipfile.BadZipFile as exc:
        raise ExtractError("arquivo corrompido ou protegido por senha") from exc


def _docx(path: Path) -> Extraction:
    import docx
    from docx.table import Table

    _check_zip(path)
    doc = docx.Document(io.BytesIO(path.read_bytes()))
    ex = Extraction()
    heading: str | None = None
    buf: list[str] = []

    def flush() -> None:
        if buf:
            ex.segments.append(Segment("\n".join(buf), location=heading))
            buf.clear()

    for block in doc.iter_inner_content():
        if isinstance(block, Table):
            for row in block.rows:
                cells = list(dict.fromkeys(c.text.strip() for c in row.cells))  # células mescladas repetem
                if any(cells):
                    buf.append(" | ".join(cells))
            continue
        text = block.text.strip()
        if not text:
            continue
        style = (block.style.name or "") if block.style is not None else ""
        if style.startswith(("Heading", "Título", "Title")):
            flush()
            heading = text[:120]
        buf.append(text)
    flush()
    return ex


def _rows_to_segments(rows, sheet: str | None, ex: Extraction) -> None:
    header: list[str] = []
    buf: list[str] = []
    first = last = 0
    total = 0

    def flush() -> None:
        if buf:
            where = f"linhas {first}–{last}"
            ex.segments.append(Segment("\n".join(buf), location=f"{sheet}, {where}" if sheet else where))
            buf.clear()

    for n, row in enumerate(rows, 1):
        values = ["" if v is None else str(v).strip() for v in row]
        if not any(values):
            continue
        if not header:
            header = values
            line = " | ".join(v for v in values if v)
        else:
            line = " | ".join(f"{header[i]}: {v}" if i < len(header) and header[i] else v
                              for i, v in enumerate(values) if v)
        if not buf:
            first = n
        buf.append(line)
        last = n
        total += len(line)
        if len(buf) >= ROWS_PER_SEGMENT:
            flush()
        if total >= MAX_TEXT_CHARS:
            ex.truncated = True
            break
    flush()


def _xlsx(path: Path) -> Extraction:
    from openpyxl import load_workbook

    _check_zip(path)
    wb = load_workbook(io.BytesIO(path.read_bytes()), read_only=True, data_only=True)
    ex = Extraction()
    try:
        for ws in wb.worksheets:
            _rows_to_segments(ws.iter_rows(values_only=True), f"Planilha {ws.title}", ex)
    finally:
        wb.close()
    return ex


def decode(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")   # padrão do Windows em português


def _read_text(path: Path) -> tuple[str, bool]:
    with path.open("rb") as f:
        data = f.read(MAX_TEXT_CHARS * 4 + 1)
    text = decode(data)
    return text[:MAX_TEXT_CHARS], len(text) > MAX_TEXT_CHARS


def _csv(path: Path) -> Extraction:
    text, truncated = _read_text(path)
    sample = text[:4000]
    try:
        delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        delimiter = "\t" if path.suffix.lower() == ".tsv" else ";" if sample.count(";") > sample.count(",") else ","
    ex = Extraction(truncated=truncated)
    _rows_to_segments(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter), None, ex)
    return ex


def _text(path: Path, markdown: bool) -> Extraction:
    text, truncated = _read_text(path)
    ex = Extraction(truncated=truncated)
    if not markdown:
        ex.segments.append(Segment(text))
        return ex
    heading: str | None = None
    buf: list[str] = []
    for line in text.splitlines():
        m = re.match(r"^#{1,6}\s+(.*)", line)
        if m:
            if buf:
                ex.segments.append(Segment("\n".join(buf), location=heading))
            heading, buf = m.group(1).strip()[:120], []
        buf.append(line)
    if buf:
        ex.segments.append(Segment("\n".join(buf), location=heading))
    return ex


# ---------------------------------------------------------------------- trechos
def _split_long(text: str, limit: int) -> list[str]:
    """Quebra um texto em pedaços de até `limit`, preferindo parágrafo, linha, frase e espaço."""
    out = []
    while len(text) > limit:
        cut = -1
        for sep in ("\n\n", "\n", ". ", " "):
            cut = text.rfind(sep, limit // 2, limit)
            if cut >= 0:
                cut += len(sep)
                break
        if cut < 0:
            cut = limit
        out.append(text[:cut].strip())
        start = max(cut - CHUNK_OVERLAP, 1)
        space = text.find(" ", start, cut)
        text = text[space + 1 if space >= 0 else cut:]
    if text.strip():
        out.append(text.strip())
    return out


def chunk(segments: list[Segment]) -> list[Chunk]:
    """Junta segmentos pequenos da mesma página/seção e divide os grandes.

    Um trecho nunca atravessa páginas ou seções, para a citação apontar o lugar certo.
    """
    chunks: list[Chunk] = []
    buf: list[str] = []
    key: tuple[int | None, str | None] = (None, None)

    def flush() -> None:
        if buf:
            for part in _split_long("\n".join(buf), CHUNK_CHARS):
                chunks.append(Chunk(part, key[0], key[0], key[1]))
            buf.clear()

    for s in segments:
        if buf and ((s.page, s.location) != key or sum(map(len, buf)) + len(s.text) > CHUNK_CHARS):
            flush()
        key = (s.page, s.location)
        buf.append(s.text)
    flush()
    return chunks
