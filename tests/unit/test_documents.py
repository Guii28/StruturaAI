"""Fase 7: extração por formato, trechos, pastas autorizadas, varredura, serviço de documentos,
leitor de páginas e pesquisa na internet (com provedor e leitor falsos)."""

from __future__ import annotations

import asyncio
import os
import sqlite3
import subprocess
from pathlib import Path

import docx
import httpx
import pytest
from openpyxl import Workbook

from struturaai.core.ai.permissions import PermissionService
from struturaai.core.ai.tools import research_tools
from struturaai.core.ai.tools.base import ToolContext, ToolExecutor, ToolRegistry
from struturaai.core.db.connection import open_database
from struturaai.core.db.migrate import migrate
from struturaai.core.documents import files
from struturaai.core.documents.extract import CHUNK_CHARS, ExtractError, Segment, chunk, extract
from struturaai.core.documents.service import DocumentService
from struturaai.core.documents.sources import SourceLog
from struturaai.core.events import EventBus
from struturaai.core.memory.store import MemoryStore
from struturaai.core.repositories.operations import OperationRepository
from struturaai.core.repositories.settings import SettingsRepository
from struturaai.core.research import reader
from struturaai.core.research.duckduckgo import DuckDuckGo
from struturaai.core.research.provider import SearchError, SearchResult
from struturaai.core.research.service import ResearchService


def make_pdf(path: Path, pages: list[str]) -> Path:
    """PDF mínimo escrito à mão. Texto vazio = página sem camada de texto."""
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    kids = []
    for text in pages:
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("cp1252") if text else b""
        number = len(objs) + 1
        kids.append(f"{number} 0 R")
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {number + 1} 0 R "
                    "/Resources << /Font << /F1 3 0 R >> >> >>".encode())
        objs.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream))
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>".encode()
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    path.write_bytes(bytes(out))
    return path


def _text_of(ex) -> str:
    return "\n".join(s.text for s in ex.segments)


# ---------------------------------------------------------------------- extração
def test_pdf_com_duas_paginas(tmp_path):
    ex = extract(make_pdf(tmp_path / "contrato.pdf", ["Contrato de aluguel", "Multa de tres alugueis"]))
    assert ex.page_count == 2 and not ex.needs_ocr
    assert [(s.page, s.text) for s in ex.segments] == [(1, "Contrato de aluguel"), (2, "Multa de tres alugueis")]


def test_pdf_digitalizado_pede_ocr(tmp_path):
    ex = extract(make_pdf(tmp_path / "scan.pdf", ["", ""]))
    assert ex.needs_ocr and ex.segments == [] and ex.page_count == 2


def test_docx_com_titulos_e_tabela(tmp_path):
    d = docx.Document()
    d.add_heading("Garantia", level=1)
    d.add_paragraph("A garantia dura doze meses.")
    table = d.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text, table.rows[0].cells[1].text = "Peça", "Compressor"
    d.add_heading("Pagamento", level=1)
    d.add_paragraph("Pagamento em três parcelas.")
    d.save(tmp_path / "a.docx")
    ex = extract(tmp_path / "a.docx")
    assert [s.location for s in ex.segments] == ["Garantia", "Pagamento"]
    assert "doze meses" in ex.segments[0].text and "Peça | Compressor" in ex.segments[0].text


def test_xlsx_com_cabecalho_e_linhas(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Vendas"
    ws.append(["Cliente", "Valor"])
    ws.append(["Marina", 1500])
    ws.append([None, None])
    ws.append(["Deivis", 900])
    wb.save(tmp_path / "v.xlsx")
    ex = extract(tmp_path / "v.xlsx")
    assert "Cliente: Marina | Valor: 1500" in _text_of(ex)
    assert ex.segments[0].location == "Planilha Vendas, linhas 1–4"


def test_csv_com_ponto_e_virgula_e_decimais(tmp_path):
    (tmp_path / "p.csv").write_text("produto;preco\nCaneta;1,50\nCaderno;12,90\n", encoding="utf-8")
    ex = extract(tmp_path / "p.csv")
    assert "produto: Caneta | preco: 1,50" in _text_of(ex)
    assert ex.segments[0].location == "linhas 1–3"


def test_txt_em_cp1252_e_markdown(tmp_path):
    (tmp_path / "t.txt").write_bytes("Reunião às três — orçamento".encode("cp1252"))
    assert _text_of(extract(tmp_path / "t.txt")) == "Reunião às três — orçamento"
    (tmp_path / "m.md").write_text("intro\n# Prazos\nentrega em maio\n## Custos\nR$ 10", encoding="utf-8")
    ex = extract(tmp_path / "m.md")
    assert [s.location for s in ex.segments] == [None, "Prazos", "Custos"]


def test_imagem_sem_ocr(tmp_path):
    (tmp_path / "foto.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    ex = extract(tmp_path / "foto.png")
    assert ex.needs_ocr and ex.segments == []


@pytest.mark.parametrize("name", ["x.pdf", "x.docx", "x.xlsx", "x.xyz"])
def test_arquivo_corrompido_ou_desconhecido(tmp_path, name):
    (tmp_path / name).write_bytes(b"isto nao e um arquivo valido")
    with pytest.raises(ExtractError):
        extract(tmp_path / name)


# ---------------------------------------------------------------------- trechos
def test_trechos_nao_atravessam_paginas_nem_secoes():
    segs = [Segment("alfa " * 500, page=1), Segment("beta curto", page=2), Segment("gama", page=2),
            Segment("delta", location="Seção")]
    out = chunk(segs)
    assert all(len(c.text) <= CHUNK_CHARS for c in out)
    first = [c for c in out if c.page_from == 1]
    assert len(first) >= 2 and all("beta" not in c.text and c.page_to == 1 for c in first)
    assert [c.text for c in out if c.page_from == 2] == ["beta curto\ngama"]
    assert (out[-1].text, out[-1].location, out[-1].page_from) == ("delta", "Seção", None)


def test_texto_sem_espacos_e_dividido_sem_perder_o_fim():
    out = chunk([Segment("x" * 3000 + "FIM")])
    assert out[-1].text.endswith("FIM") and all(len(c.text) <= CHUNK_CHARS for c in out)


# ---------------------------------------------------------------------- pastas e varredura
def test_pastas_que_nao_podem_ser_autorizadas(tmp_path):
    data = tmp_path / "dados"
    (data / "sub").mkdir(parents=True)
    (tmp_path / "arq.txt").write_text("x")
    refused = ["", "relativa/pasta", str(tmp_path / "nao-existe"), str(tmp_path / "arq.txt"),
               Path(tmp_path.anchor).as_posix(), str(Path.home()), str(Path.home().parent),
               str(data), str(data / "sub"), str(tmp_path)]    # a última contém a pasta de dados
    if os.environ.get("SystemRoot"):
        refused.append(os.environ["SystemRoot"])
    for raw in refused:
        with pytest.raises(ValueError):
            files.check_new_root(raw, data)
    ok = tmp_path / "arquivos"
    ok.mkdir()
    assert files.check_new_root(f'"{ok}"', data) == ok.resolve()


def _junction(link: Path, target: Path) -> None:
    if os.name != "nt":
        pytest.skip("junções só existem no Windows")
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)


def test_pasta_de_dados_alcancada_por_juncao_tambem_e_recusada(tmp_path):
    (tmp_path / "real" / "dados").mkdir(parents=True)
    _junction(tmp_path / "atalho", tmp_path / "real")
    with pytest.raises(ValueError):
        files.check_new_root(str(tmp_path / "real" / "dados"), tmp_path / "atalho" / "dados")


def test_varredura_ignora_ocultos_temporarios_e_juncoes(tmp_path):
    root, outside = tmp_path / "pasta", tmp_path / "fora"
    for d in (root / "sub", root / ".git", root / "node_modules", outside):
        d.mkdir(parents=True)
    for p in ("a.txt", "sub/b.md", "~$a.docx", ".env.txt", ".git/c.txt", "node_modules/d.txt", "programa.exe",
              "oculto.txt", "rascunho.tmp.txt"):
        (root / p).write_text("conteúdo")
    (outside / "segredo.txt").write_text("não pode")
    if os.name == "nt":
        subprocess.run(["attrib", "+h", str(root / "oculto.txt")], check=True)
    _junction(root / "atalho", outside)
    found = {os.path.relpath(f.path, root).replace("\\", "/") for f in files.scan(str(root), True, ["*.tmp.txt"]).files}
    assert found == {"a.txt", "sub/b.md"}
    assert [Path(f.path).name for f in files.scan(str(root), False, ["*.tmp.txt"]).files] == ["a.txt"]
    with pytest.raises(OSError):
        files.scan(str(tmp_path / "sumiu"))


# ---------------------------------------------------------------------- serviço (sem Core)
class _Jobs:
    def __init__(self):
        self.handlers, self.queue = {}, []

    def register(self, kind, handler):
        self.handlers[kind] = handler

    def on_idle(self, fn):
        pass

    def enqueue(self, kind, payload, priority=100):
        self.queue.append((priority, kind, payload))

    async def run(self):
        while self.queue:
            self.queue.sort(key=lambda j: j[0])
            _, kind, payload = self.queue.pop(0)
            await self.handlers[kind](payload)


class _NoVectors:
    has_vec = False

    def model(self):
        return None


class _Ocr:
    label = "OCR falso"

    def read_image(self, path):
        return "texto lido da imagem"

    def read_pdf_page(self, path, page_index):
        return f"pagina {page_index + 1} reconhecida"


@pytest.fixture
def conn(tmp_path):
    c = open_database(tmp_path / "db.sqlite")
    migrate(c, None)
    yield c
    c.close()


@pytest.fixture
def docs(conn, tmp_path):
    return DocumentService(conn, EventBus(), SettingsRepository(conn), MemoryStore(conn), _NoVectors(), _Jobs(),
                           PermissionService(conn), tmp_path / "dados")


def _run(docs):
    asyncio.run(docs.jobs.run())


def _by_name(docs):
    return {d["title"]: d for d in docs.list()}


def _folder(tmp_path, *parts) -> Path:
    d = tmp_path.joinpath("arquivos", *parts)
    d.mkdir(parents=True, exist_ok=True)
    return d


def test_pastas_sobrepostas_sao_recusadas(docs, tmp_path):
    sub = _folder(tmp_path, "sub")
    root = docs.add_root(str(sub.parent))
    for p in (sub.parent, sub):
        with pytest.raises(ValueError):
            docs.add_root(str(p))
    docs.remove_root(root["id"])
    docs.add_root(str(sub))
    with pytest.raises(ValueError):
        docs.add_root(str(sub.parent))
    with pytest.raises(ValueError):          # desfazer a retirada não pode criar sobreposição
        docs.restore_root(root["id"])


@pytest.mark.parametrize("first,second", [("pai", "filha"), ("filha", "pai")])
def test_autorizar_pasta_pai_ou_filha_de_uma_retirada(docs, tmp_path, first, second):
    folders = {"pai": _folder(tmp_path), "filha": _folder(tmp_path, "sub")}
    (folders["filha"] / "nota.txt").write_text("senha do portão azul")
    root = docs.add_root(str(folders[first]))
    _run(docs)
    docs.remove_root(root["id"])
    assert docs.list() == []
    new = docs.add_root(str(folders[second]))
    _run(docs)
    doc = _by_name(docs)["nota.txt"]
    assert doc["status"] == "indexed" and doc["root_id"] == new["id"]
    # e de volta: retirar a segunda e desfazer a retirada da primeira
    docs.remove_root(new["id"])
    docs.restore_root(root["id"])
    _run(docs)
    assert _by_name(docs)["nota.txt"]["root_id"] == root["id"]


def test_retirar_pasta_apaga_tambem_o_texto_de_documento_excluido(docs, conn, tmp_path):
    folder = _folder(tmp_path)
    (folder / "nota.txt").write_text("conteúdo sigiloso")
    root = docs.add_root(str(folder))
    _run(docs)
    docs.store.delete_node(docs.find("nota.txt"), actor="user")
    docs.rescan()
    _run(docs)
    assert docs.list() == []           # o que o usuário excluiu não volta na varredura
    docs.remove_root(root["id"])
    assert conn.execute("SELECT COUNT(*) FROM doc_chunk").fetchone()[0] == 0


def test_ocr_ligado_depois_reprocessa_o_mesmo_arquivo(docs, tmp_path):
    folder = _folder(tmp_path)
    (folder / "foto.png").write_bytes(b"\x89PNG")
    make_pdf(folder / "scan.pdf", [""])
    docs.add_root(str(folder))
    _run(docs)
    assert {d["status"] for d in docs.list()} == {"needs_ocr"}
    docs.ocr = _Ocr()
    docs.rescan()
    _run(docs)
    assert {d["status"] for d in docs.list()} == {"indexed"}


def test_erro_continua_erro_quando_so_a_data_muda(docs, tmp_path):
    folder = _folder(tmp_path)
    (folder / "ruim.pdf").write_bytes(b"lixo")
    docs.add_root(str(folder))
    _run(docs)
    assert _by_name(docs)["ruim.pdf"]["status"] == "error"
    os.utime(folder / "ruim.pdf", (1_700_000_000, 1_700_000_000))
    docs.rescan()
    _run(docs)
    doc = _by_name(docs)["ruim.pdf"]
    assert doc["status"] == "error" and doc["error"]


def test_aumentar_o_limite_reprocessa_arquivo_grande(docs, tmp_path):
    folder = _folder(tmp_path)
    (folder / "grande.txt").write_text("palavra " * 200_000)   # ~1,5 MB
    docs.settings.set_many({"documents.max_file_mb": 1})
    docs.add_root(str(folder))
    _run(docs)
    assert _by_name(docs)["grande.txt"]["status"] == "too_large"
    docs.settings.set_many({"documents.max_file_mb": 5})
    docs.rescan()
    _run(docs)
    assert _by_name(docs)["grande.txt"]["status"] == "indexed"


def test_pasta_indisponivel_mantem_o_indice(docs, tmp_path):
    folder = _folder(tmp_path)
    (folder / "nota.txt").write_text("fica guardado")
    docs.add_root(str(folder))
    _run(docs)
    folder.rename(tmp_path / "desconectada")
    docs.rescan()
    _run(docs)
    assert _by_name(docs)["nota.txt"]["status"] == "indexed"
    assert "indisponível" in docs.roots()[0]["error"]


# ---------------------------------------------------------------------- leitor e pesquisa
@pytest.mark.parametrize("url", [
    "http://localhost/x", "http://127.0.0.1:11434/api", "http://[::1]/", "http://10.0.0.5/", "http://192.168.0.1/",
    "http://169.254.169.254/latest", "http://[::ffff:127.0.0.1]/", "http://224.0.0.1/", "file:///C:/segredo.txt",
    "ftp://exemplo.com/a", "http://usuario:senha@8.8.8.8/", "http://[quebrado", "http://8.8.8.8:99999/", "nada"])
def test_leitor_recusa_enderecos_internos(url):
    assert asyncio.run(reader.is_public_url(url)) is False
    assert asyncio.run(reader.read_page(url)) == ""


def test_leitor_aceita_ip_publico():
    assert asyncio.run(reader.is_public_url("https://8.8.8.8/pagina")) is True   # IP literal: sem rede


class _Provider:
    code, label = "falso", "Falso"

    def __init__(self):
        self.ok = True
        self.queries = []

    def configured(self):
        return self.ok

    async def search(self, query, limit):
        self.queries.append((query, limit))
        return [SearchResult(f"Título {i}", f"https://exemplo.test/{i}", "resumo") for i in range(5)]


def test_pesquisa_desligada_por_padrao_e_ferramenta_oculta(conn):
    settings, bus, provider, sources, read = SettingsRepository(conn), EventBus(), _Provider(), SourceLog(), []

    async def fake_reader(url):
        read.append(url)
        return "texto da página " * 400

    research = ResearchService(settings, None, sources, providers={"falso": provider}, reader=fake_reader)
    registry = ToolRegistry()
    research_tools.register(registry, research, bus)
    executor = ToolExecutor(registry, PermissionService(conn), OperationRepository(conn), bus)

    def names():
        return {t["function"]["name"] for t in registry.for_model()}

    def apply(values):
        settings.set_many(values)
        bus.emit("settings.changed", {})

    assert research.status() == {"enabled": False, "available": False,
                                 "providers": [{"code": "falso", "label": "Falso", "configured": True}]}
    assert names() == set()
    with pytest.raises(SearchError):
        asyncio.run(research.search("preço do aço"))
    call = asyncio.run(executor.execute("pesquisar_internet", {"consulta": "preço"}, ToolContext()))
    assert call.status == "invalid" and provider.queries == []

    apply({"research.enabled": True})                  # ligado, mas com provedor que não existe aqui
    assert names() == set() and not research.available()
    apply({"research.provider": "falso"})
    assert names() == {"pesquisar_internet", "salvar_pesquisa"} and research.available()

    out = asyncio.run(research.search("preço do aço", "msg1"))
    assert [r["referencia"] for r in out] == ["W1", "W2", "W3", "W4", "W5"]
    assert len(read) == 3 and len(out[0]["conteudo"]) == 2500 and out[4]["conteudo"] == ""
    assert provider.queries == [("preço do aço", 5)]
    assert [s["url"] for s in sources.take("msg1")] == [r["url"] for r in out]

    provider.ok = False
    assert not research.available()
    apply({"research.enabled": False})
    assert names() == set()


def test_conversa_de_um_espaco_nao_ve_documentos_de_outro():
    from struturaai.core.documents.service import DocumentService
    from struturaai.core.memory.search import Scope

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE node(id TEXT, space_id TEXT)")
    conn.execute("CREATE TABLE edge(src_id TEXT, dst_id TEXT, rel_type TEXT, deleted_at TEXT)")
    conn.executemany("INSERT INTO node VALUES (?,?)",
                     [("do_espaco", "s1"), ("de_outro", "s2"), ("geral", None), ("projeto_alheio", None)])
    conn.execute("INSERT INTO edge VALUES ('projeto_alheio', 'p2', 'attached_to', NULL)")
    service = DocumentService.__new__(DocumentService)
    service.conn = conn
    scope = Scope("s1", {"s1"}, "Cliente A")
    assert [d for d in ("do_espaco", "de_outro", "geral", "projeto_alheio") if service.in_scope(d, scope)] == [
        "do_espaco", "geral"]


_DDG_HTML = """<html><body><div id="links">
<div class="result results_links result--ad"><div class="result__body">
  <h2><a class="result__a" href="https://duckduckgo.com/y.js?ad=1">Anúncio</a></h2></div></div>
<div class="result results_links web-result"><div class="result__body">
  <h2><a class="result__a" href="https://exemplo.test/a">Primeiro <b>resultado</b></a></h2>
  <a class="result__snippet" href="#">Um resumo</a></div></div>
<div class="result results_links web-result"><div class="result__body">
  <h2><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexemplo.test%2Fb%3Fx%3D1&rut=z">Dois</a></h2>
</div></div></div></body></html>"""


def test_duckduckgo_le_resultados_sem_anuncios():
    sent = []

    def handler(request):
        sent.append(request)
        return httpx.Response(200, text=_DDG_HTML)

    results = asyncio.run(DuckDuckGo(httpx.MockTransport(handler)).search("preço do aço", 5))
    assert results == [SearchResult("Primeiro resultado", "https://exemplo.test/a", "Um resumo"),
                       SearchResult("Dois", "https://exemplo.test/b?x=1", "")]
    assert sent[0].url.host == "html.duckduckgo.com" and b"q=pre" in sent[0].content
    assert len(asyncio.run(DuckDuckGo(httpx.MockTransport(handler)).search("aço", 1))) == 1


@pytest.mark.parametrize("status,body", [(202, "<html>anomaly</html>"), (200, "<html>verifique</html>"), (429, "")])
def test_duckduckgo_avisa_quando_nao_responde(status, body):
    provider = DuckDuckGo(httpx.MockTransport(lambda r: httpx.Response(status, text=body)))
    with pytest.raises(SearchError):
        asyncio.run(provider.search("teste", 5))


def test_duckduckgo_sem_resultados():
    page = '<html><div class="no-results">Nada</div></html>'
    provider = DuckDuckGo(httpx.MockTransport(lambda r: httpx.Response(200, text=page)))
    assert asyncio.run(provider.search("xyzzy", 5)) == []


def test_leitor_conecta_no_ip_conferido(monkeypatch):
    seen = []

    async def fake_address(url):
        return None if "interno" in url else "93.184.216.34"

    def handler(request):
        seen.append((request.url.host, request.headers["host"], request.extensions.get("sni_hostname")))
        if request.url.path == "/a":
            return httpx.Response(302, headers={"location": "/b"})
        if request.url.path == "/b":
            return httpx.Response(200, headers={"content-type": "text/plain"}, text="conteúdo")
        return httpx.Response(302, headers={"location": "http://interno.test/"})

    monkeypatch.setattr(reader, "public_address", fake_address)
    transport = httpx.MockTransport(handler)
    assert asyncio.run(reader.read_page("https://exemplo.test/a", transport)) == "conteúdo"
    assert seen == [("93.184.216.34", "exemplo.test", "exemplo.test")] * 2
    assert asyncio.run(reader.read_page("https://exemplo.test/c", transport)) == ""


def test_ocr_do_windows_le_imagem_e_pdf_digitalizado(tmp_path):
    from PIL import Image, ImageDraw, ImageFont

    from struturaai.core.documents import windows_ocr
    from struturaai.core.documents.extract import ExtractError, extract

    ocr = windows_ocr.create()
    if ocr is None:
        pytest.skip("Windows sem OCR")
    image = Image.new("RGB", (1400, 300), "white")
    ImageDraw.Draw(image).text((60, 100), "CONTRATO DE ALUGUEL", font=ImageFont.truetype("arial.ttf", 64),
                               fill="black")
    for name in ("foto.png", "digitalizado.pdf"):
        image.save(tmp_path / name)
        out = extract(tmp_path / name, ocr)
        assert "CONTRATO DE ALUGUEL" in out.segments[0].text and not out.needs_ocr
    (tmp_path / "ruim.png").write_bytes(b"isto nao e uma imagem")
    with pytest.raises(ExtractError):
        extract(tmp_path / "ruim.png", ocr)
