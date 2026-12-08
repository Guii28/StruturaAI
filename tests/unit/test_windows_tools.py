"""Fase 9: ações no Windows. Validação de caminhos, programas, mover/renomear e desfazer (sem abrir nada)."""

from __future__ import annotations

import asyncio
import os
import subprocess

import pytest

from struturaai.core.ai.permissions import CATEGORIES, PermissionService
from struturaai.core.ai.tools import windows_tools
from struturaai.core.ai.tools.base import ToolContext, ToolError, ToolExecutor, ToolRegistry
from struturaai.core.db.connection import open_database
from struturaai.core.db.migrate import migrate
from struturaai.core.events import EventBus
from struturaai.core.repositories.operations import OperationRepository
from struturaai.core.windows import programs
from struturaai.core.windows.guard import check_name, resolve_inside


class FakeLauncher:
    def __init__(self):
        self.files, self.urls = [], []

    def startfile(self, path):
        self.files.append(path)

    def open_url(self, url):
        self.urls.append(url)
        return True


@pytest.fixture
def env(tmp_path):
    conn = open_database(tmp_path / "db.sqlite")
    migrate(conn, None)
    root = tmp_path / "autorizada"
    root.mkdir()
    outside = tmp_path / "fora"
    outside.mkdir()
    registry, launcher, perm = ToolRegistry(), FakeLauncher(), PermissionService(conn)
    windows_tools.register(registry, lambda: [str(root)], launcher)
    for cat in ("abrir_arquivos", "abrir_programas", "criar_documentos", "organizar_arquivos"):
        perm.set_mode(cat, "allow")
    ex = ToolExecutor(registry, perm, OperationRepository(conn), EventBus())
    yield type("E", (), {"root": root, "outside": outside, "launcher": launcher, "ex": ex, "registry": registry,
                         "run": staticmethod(lambda n, a: asyncio.run(ex.execute(n, a, ToolContext())))})
    conn.close()


def _link(link, target):
    try:
        os.symlink(target, link, target_is_directory=True)
    except OSError:
        r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
        if r.returncode != 0:
            pytest.skip("não foi possível criar link nem junção")


# ------------------------------------------------------------------ caminhos
def test_caminho_fora_da_pasta_dotdot_e_relativo(env):
    roots = lambda: [str(env.root)]  # noqa: E731
    (env.root / "a.txt").write_text("x")
    assert resolve_inside(str(env.root / "a.txt"), roots).name == "a.txt"
    for bad in (str(env.outside), str(env.root / ".." / "fora"), "a.txt", "", str(env.root) + "x"):
        with pytest.raises(ToolError):
            resolve_inside(bad, roots)
    with pytest.raises(ToolError):
        resolve_inside(str(env.root / "nao.txt"), roots)


def test_sem_pastas_autorizadas_nada_acontece(env):
    with pytest.raises(ToolError, match="autorizada"):
        resolve_inside(str(env.root), lambda: [])


def test_link_que_escapa_e_recusado(env):
    (env.outside / "segredo.txt").write_text("s")
    _link(env.root / "atalho", env.outside)
    call = env.run("abrir_arquivo", {"caminho": str(env.root / "atalho" / "segredo.txt")})
    assert call.status == "failed" and "fora" in call.error and env.launcher.files == []
    call = env.run("mover_arquivo", {"origem": str(env.root / "atalho" / "segredo.txt"),
                                     "destino_pasta": str(env.root)})
    assert call.status == "failed" and (env.outside / "segredo.txt").exists()
    # link para dentro da pasta: o próprio link não é movido nem renomeado
    (env.root / "real").mkdir()
    _link(env.root / "ln", env.root / "real")
    assert env.run("renomear_arquivo", {"caminho": str(env.root / "ln"), "novo_nome": "x"}).status == "failed"


@pytest.mark.parametrize("nome", ["a.exe", "a.BAT", "a.cmd", "a.ps1", "a.vbs", "a.js", "a.msi", "a.scr", "a.lnk"])
def test_executaveis_nao_sao_abertos(env, nome):
    (env.root / nome).write_text("x")
    call = env.run("abrir_arquivo", {"caminho": str(env.root / nome)})
    assert call.status == "failed" and env.launcher.files == []


def test_abre_arquivo_e_pasta_autorizados(env):
    (env.root / "nota.txt").write_text("x")
    assert env.run("abrir_arquivo", {"caminho": str(env.root / "nota.txt")}).status == "done"
    assert env.run("abrir_arquivo", {"caminho": str(env.root)}).status == "done"
    assert len(env.launcher.files) == 2
    assert env.registry.get("abrir_arquivo").undo is None


def test_nomes_invalidos():
    for bad in ("", "..", "a/b", "a\\b", "con", "NUL.txt", "a.", "a:b", "a*"):
        with pytest.raises(ToolError):
            check_name(bad)
    assert check_name("Relatório 2026.pdf") == "Relatório 2026.pdf"


# ------------------------------------------------------------------ site
def test_abrir_site_so_http_https(env):
    ok = env.run("abrir_site", {"url": "https://exemplo.com/a?b=1"})
    assert ok.status == "done" and env.launcher.urls == ["https://exemplo.com/a?b=1"]
    for bad in ("file:///C:/Windows/notepad.exe", "javascript:alert(1)", "ftp://x.com", "exemplo.com",
                "https://", "https://user:senha@x.com", "https://x.com/a b"):
        assert env.run("abrir_site", {"url": bad}).status == "failed", bad
    assert len(env.launcher.urls) == 1


# ------------------------------------------------------------------ programas
@pytest.fixture
def menu(tmp_path, monkeypatch):
    appdata, progdata = tmp_path / "AppData", tmp_path / "ProgramData"
    for base, names in ((appdata, ["Google Chrome", "Word"]),
                        (progdata, ["Microsoft Word Viewer", "Microsoft Excel", "Uninstall Chrome", "Word"])):
        d = base / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Sub"
        d.mkdir(parents=True)
        for n in names:
            (d / f"{n}.lnk").write_text("x")
    monkeypatch.setenv("APPDATA", str(appdata))
    monkeypatch.setenv("PROGRAMDATA", str(progdata))
    return tmp_path


def test_resolucao_de_programas(menu):
    p, c = programs.resolve("chrome")
    assert p.name == "Google Chrome" and p.target.endswith("Google Chrome.lnk") and c == []
    assert programs.resolve("google chrome")[0].name == "Google Chrome"
    assert programs.resolve("excel")[0].name == "Microsoft Excel"
    assert programs.resolve("wrod")[0].name == "Word"            # aproximado
    assert programs.resolve("Word")[0].name == "Word"            # exato vence o parcial
    assert programs.resolve("microsoft")[0] is None              # ambíguo
    assert {x.name for x in programs.resolve("microsoft")[1]} == {"Microsoft Word Viewer", "Microsoft Excel"}
    assert programs.resolve("bloco de notas")[0].target == "notepad.exe"
    assert programs.resolve("calc")[0].target == "calc.exe"
    assert programs.resolve("desinstalar chrome")[0] is None      # atalhos de desinstalação ficam de fora
    assert programs.resolve("")[0] is None


def test_abrir_programa_pergunta_quando_ambiguo(env, menu):
    amb = env.run("abrir_programa", {"nome": "microsoft"})
    assert amb.status == "done" and amb.result["aberto"] is False and len(amb.result["candidatos"]) == 2
    assert env.launcher.files == []
    ok = env.run("abrir_programa", {"nome": "chrome"})
    assert ok.result["aberto"] is True and env.launcher.files[0].endswith("Google Chrome.lnk")
    assert env.run("abrir_programa", {"nome": "zzzzqq"}).status == "failed"


def test_programa_nao_aceita_caminho_nem_argumento(env, menu):
    for nome in (r"C:\Windows\System32\cmd.exe", "notepad.exe C:\\x", "cmd /c calc", "powershell"):
        call = env.run("abrir_programa", {"nome": nome})
        assert not env.launcher.files and call.status in ("failed", "done"), nome
        assert call.status == "failed" or call.result["aberto"] is False


# ------------------------------------------------------------------ pasta, mover, renomear
def test_criar_pasta_e_desfazer_so_se_vazia(env):
    alvo = env.root / "Nova"
    call = env.run("criar_pasta", {"caminho": str(alvo)})
    assert call.status == "done" and alvo.is_dir()
    assert env.run("criar_pasta", {"caminho": str(alvo)}).status == "failed"
    assert env.run("criar_pasta", {"caminho": str(env.outside / "x")}).status == "failed"
    assert env.run("criar_pasta", {"caminho": str(env.root / "a" / "b")}).status == "failed"  # pai inexistente
    (alvo / "dentro.txt").write_text("x")
    with pytest.raises(ToolError, match="vazia"):
        asyncio.run(env.ex.undo(call.operation_id))
    assert alvo.exists()
    (alvo / "dentro.txt").unlink()
    asyncio.run(env.ex.undo(call.operation_id))
    assert not alvo.exists()


def test_mover_nao_sobrescreve_e_desfaz(env):
    (env.root / "a.txt").write_text("A")
    (env.root / "dest").mkdir()
    call = env.run("mover_arquivo", {"origem": str(env.root / "a.txt"), "destino_pasta": str(env.root / "dest")})
    assert call.status == "done" and (env.root / "dest" / "a.txt").read_text() == "A"
    # origem ocupada → desfazer recusa
    (env.root / "a.txt").write_text("OUTRO")
    with pytest.raises(ToolError, match="ocupado"):
        asyncio.run(env.ex.undo(call.operation_id))
    assert (env.root / "dest" / "a.txt").read_text() == "A"
    (env.root / "a.txt").unlink()
    asyncio.run(env.ex.undo(call.operation_id))
    assert (env.root / "a.txt").read_text() == "A" and not (env.root / "dest" / "a.txt").exists()


def test_mover_nao_sobrescreve_destino_existente(env):
    (env.root / "a.txt").write_text("novo")
    (env.root / "dest").mkdir()
    (env.root / "dest" / "a.txt").write_text("antigo")
    call = env.run("mover_arquivo", {"origem": str(env.root / "a.txt"), "destino_pasta": str(env.root / "dest")})
    assert call.status == "failed"
    assert (env.root / "dest" / "a.txt").read_text() == "antigo" and (env.root / "a.txt").read_text() == "novo"


def test_mover_para_fora_ou_pasta_para_dentro_de_si_ou_a_raiz(env):
    (env.root / "a.txt").write_text("A")
    (env.root / "p").mkdir()
    assert env.run("mover_arquivo", {"origem": str(env.root / "a.txt"),
                                     "destino_pasta": str(env.outside)}).status == "failed"
    assert env.run("mover_arquivo", {"origem": str(env.outside), "destino_pasta": str(env.root)}).status == "failed"
    assert env.run("mover_arquivo", {"origem": str(env.root / "p"),
                                     "destino_pasta": str(env.root / "p")}).status == "failed"
    assert env.run("mover_arquivo", {"origem": str(env.root), "destino_pasta": str(env.root)}).status == "failed"
    assert env.run("renomear_arquivo", {"caminho": str(env.root), "novo_nome": "x"}).status == "failed"


def test_renomear_nao_sobrescreve_e_desfaz(env):
    (env.root / "a.txt").write_text("A")
    (env.root / "b.txt").write_text("B")
    assert env.run("renomear_arquivo", {"caminho": str(env.root / "a.txt"), "novo_nome": "b.txt"}).status == "failed"
    assert (env.root / "b.txt").read_text() == "B"
    for ruim in ("../c.txt", "c/d.txt", "virus.exe", ""):
        assert env.run("renomear_arquivo", {"caminho": str(env.root / "a.txt"), "novo_nome": ruim}).status in (
            "failed", "invalid"), ruim
    call = env.run("renomear_arquivo", {"caminho": str(env.root / "a.txt"), "novo_nome": "c.txt"})
    assert call.status == "done" and (env.root / "c.txt").exists() and not (env.root / "a.txt").exists()
    asyncio.run(env.ex.undo(call.operation_id))
    assert (env.root / "a.txt").exists() and not (env.root / "c.txt").exists()


def test_renomear_so_mudando_maiusculas(env):
    (env.root / "a.txt").write_text("A")
    call = env.run("renomear_arquivo", {"caminho": str(env.root / "a.txt"), "novo_nome": "A.txt"})
    assert call.status == "done" and "A.txt" in os.listdir(env.root)
    asyncio.run(env.ex.undo(call.operation_id))
    assert "a.txt" in os.listdir(env.root)


def test_nenhuma_ferramenta_usa_comandos_windows(env):
    assert {env.registry.get(n).category for n in env.registry.names()} <= {c.code for c in CATEGORIES} - {
        "comandos_windows"}
    assert env.registry.names() == ["abrir_arquivo", "abrir_programa", "abrir_site", "criar_pasta",
                                    "mover_arquivo", "renomear_arquivo"]
