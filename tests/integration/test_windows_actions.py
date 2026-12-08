"""Fase 9: ações no Windows pelo ToolExecutor e pelas permissões reais (banco real, nada é aberto de verdade)."""

from __future__ import annotations

import asyncio

import pytest

from struturaai.core.ai.permissions import PermissionService
from struturaai.core.ai.tools import windows_tools
from struturaai.core.ai.tools.base import ToolContext, ToolExecutor, ToolRegistry
from struturaai.core.db.connection import open_database
from struturaai.core.db.migrate import migrate
from struturaai.core.events import EventBus
from struturaai.core.repositories.operations import OperationRepository


class FakeLauncher:
    def __init__(self):
        self.files, self.urls = [], []

    def startfile(self, path):
        self.files.append(path)

    def open_url(self, url):
        self.urls.append(url)
        return True


@pytest.fixture
def world(tmp_path):
    conn = open_database(tmp_path / "db.sqlite")
    migrate(conn, None)
    root = tmp_path / "docs"
    root.mkdir()
    registry, launcher, bus = ToolRegistry(), FakeLauncher(), EventBus()
    windows_tools.register(registry, lambda: [str(root)], launcher)
    perm, ops = PermissionService(conn), OperationRepository(conn)
    ex = ToolExecutor(registry, perm, ops, bus)
    yield type("W", (), {"root": root, "launcher": launcher, "ex": ex, "perm": perm, "ops": ops,
                         "registry": registry, "conn": conn})
    conn.close()


def test_confirmacao_auditoria_e_desfazer(world):
    alvo = world.root / "Clientes"

    async def scenario():
        task = asyncio.create_task(world.ex.execute("criar_pasta", {"caminho": str(alvo)}, ToolContext()))
        for _ in range(100):                       # categoria em "confirmar": espera o clique do usuário
            if world.ex.pending_ids:
                break
            await asyncio.sleep(0.01)
        assert len(world.ex.pending_ids) == 1 and not alvo.exists() and not task.done()
        op_id = world.ex.pending_ids[0]
        assert world.ops.get(op_id)["status"] == "pending"
        assert world.ex.decide(op_id, True)
        return await task

    call = asyncio.run(scenario())
    assert call.status == "done" and alvo.is_dir()
    op = world.ops.get(call.operation_id)
    assert (op["tool"], op["category"], op["decision"], op["status"]) == ("criar_pasta", "criar_documentos",
                                                                         "confirmed", "done")
    assert op["can_undo"] and op["requested_by"] == "ai"
    asyncio.run(world.ex.undo(call.operation_id))
    assert not alvo.exists() and world.ops.get(call.operation_id)["undone_at"]


def test_negar_confirmacao_nao_executa(world):
    (world.root / "a.txt").write_text("x")

    async def scenario():
        task = asyncio.create_task(world.ex.execute("abrir_arquivo", {"caminho": str(world.root / "a.txt")},
                                                    ToolContext()))
        while not world.ex.pending_ids:
            await asyncio.sleep(0.01)
        world.ex.decide(world.ex.pending_ids[0], False)
        return await task

    call = asyncio.run(scenario())
    assert call.status == "denied" and world.launcher.files == []
    assert world.ops.get(call.operation_id)["status"] == "denied"


def test_mover_confirmado_e_desfeito_com_auditoria(world):
    (world.root / "a.txt").write_text("A")
    (world.root / "dest").mkdir()

    async def scenario():
        task = asyncio.create_task(world.ex.execute(
            "mover_arquivo", {"origem": str(world.root / "a.txt"), "destino_pasta": str(world.root / "dest")},
            ToolContext()))
        while not world.ex.pending_ids:
            await asyncio.sleep(0.01)
        world.ex.decide(world.ex.pending_ids[0], True)
        return await task

    call = asyncio.run(scenario())
    assert call.status == "done" and (world.root / "dest" / "a.txt").exists()
    assert world.ops.get(call.operation_id)["category"] == "organizar_arquivos"
    asyncio.run(world.ex.undo(call.operation_id))
    assert (world.root / "a.txt").exists()


def test_acao_fora_da_pasta_falha_e_fica_registrada(world):
    world.perm.set_mode("criar_documentos", "allow")
    call = asyncio.run(world.ex.execute("criar_pasta", {"caminho": str(world.root.parent / "fora")}, ToolContext()))
    assert call.status == "failed" and not (world.root.parent / "fora").exists()
    assert world.ops.get(call.operation_id)["status"] == "failed"


def test_abrir_nao_pode_ser_desfeito(world):
    world.perm.set_mode("abrir_arquivos", "allow")
    call = asyncio.run(world.ex.execute("abrir_arquivo", {"caminho": str(world.root)}, ToolContext()))
    assert call.status == "done" and world.launcher.files
    assert not world.ops.get(call.operation_id)["can_undo"]


def test_nenhuma_ferramenta_registrada_usa_comandos_windows(world):
    assert "comandos_windows" not in world.registry.categories()
    assert world.perm.mode("comandos_windows") == "block"


@pytest.mark.parametrize("tool,args,categoria", [
    ("abrir_arquivo", {"caminho": "{root}"}, "abrir_arquivos"),
    ("abrir_site", {"url": "https://exemplo.com"}, "abrir_programas"),
    ("abrir_programa", {"nome": "calc"}, "abrir_programas"),
    ("criar_pasta", {"caminho": "{root}\\nova"}, "criar_documentos"),
    ("mover_arquivo", {"origem": "{root}\\a", "destino_pasta": "{root}"}, "organizar_arquivos"),
    ("renomear_arquivo", {"caminho": "{root}\\a", "novo_nome": "b"}, "organizar_arquivos"),
])
def test_categoria_bloqueada_nunca_executa(world, tool, args, categoria):
    (world.root / "a").write_text("x")
    world.perm.set_mode(categoria, "block")
    args = {k: v.format(root=world.root) for k, v in args.items()}
    call = asyncio.run(world.ex.execute(tool, args, ToolContext()))
    assert call.status == "blocked" and not world.ex.pending_ids
    assert world.launcher.files == [] and world.launcher.urls == []
    assert sorted(p.name for p in world.root.iterdir()) == ["a"]
    assert world.ops.get(call.operation_id)["status"] == "blocked"
