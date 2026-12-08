"""Fase 6: etapas, itens, vínculos, visões da §8.3, arquivos e ferramentas da IA."""

from __future__ import annotations

import asyncio
from datetime import date, datetime

import pytest

from struturaai.core.ai.permissions import PermissionService
from struturaai.core.ai.tools import content_tools
from struturaai.core.ai.tools.base import ToolContext, ToolExecutor, ToolRegistry
from struturaai.core.content.store import ContentStore, parse_when
from struturaai.core.db.connection import open_database
from struturaai.core.db.migrate import migrate
from struturaai.core.events import EventBus
from struturaai.core.memory.store import MemoryStore
from struturaai.core.repositories.operations import OperationRepository
from struturaai.ui.content_controller import date_text, month_grid

NOW = datetime(2026, 12, 9, 12, 0)   # quarta-feira; semana de 07/12 a 13/12


@pytest.fixture
def conn(tmp_path):
    c = open_database(tmp_path / "db.sqlite")
    migrate(c, None)
    return c


@pytest.fixture
def mem(conn):
    return MemoryStore(conn)


@pytest.fixture
def store(mem):
    return ContentStore(mem)


def stage(store, code):
    return next(s["id"] for s in store.stages() if s["code"] == code)


def edges(conn, a, b):
    return {r[0] for r in conn.execute(
        "SELECT rel_type FROM edge WHERE src_id=? AND dst_id=? AND deleted_at IS NULL", (a, b))}


def test_dez_etapas_da_especificacao(store):
    assert [s["label"] for s in store.stages()] == [
        "Ideia", "Planejamento", "Roteiro", "Em produção", "Em edição", "Em revisão", "Aguardando aprovação",
        "Aprovado", "Agendado", "Publicado"]


def test_datas_aceitas_e_recusadas():
    assert parse_when("10/12/2026") == "2026-12-10"
    assert parse_when("10/12/2026 18:30") == "2026-12-10T18:30"
    assert parse_when("2026-12-10 09:00") == "2026-12-10T09:00"
    assert parse_when("") is None
    for bad in ("31/02/2026", "amanhã", "2026-13-01"):
        with pytest.raises(ValueError):
            parse_when(bad)


def test_item_completo_com_espaco_e_vinculos(store, mem, conn):
    client = mem.create_entity("organization", "California Garden")
    space = store.org.create_space("California Garden", kind="client", entity_id=client["id"])
    project = store.org.create_project("Lançamento", client_id=client["id"], space_id=space["id"])
    ana = mem.create_entity("person", "Ana")
    c = store.create("Reels do lançamento", project_id=project["id"], owner_id=ana["id"], platform="Instagram",
                     format="Reels", content_type="Vídeo", description="Tour", script="Cena 1", caption="Legenda",
                     planned_at="08/12/2026", publish_at="15/12/2026 18:00", notes="obs")
    assert c["client_id"] == client["id"] and c["space_id"] == space["id"]
    assert c["stage_label"] == "Ideia" and c["publish_at"] == "2026-12-15T18:00"
    assert edges(conn, c["id"], project["id"]) == {"part_of"}
    assert edges(conn, client["id"], c["id"]) == {"has_part"}
    assert edges(conn, ana["id"], c["id"]) == {"responsible_for"}
    assert mem.node(c["id"])["type"] == "content"
    store.update(c["id"], {"title": "Tour virtual", "project_id": "", "owner_id": ""})
    assert edges(conn, c["id"], project["id"]) == set() and edges(conn, ana["id"], c["id"]) == set()
    assert [i for i, _ in mem.text_search("virtual")] == [c["id"]]
    with pytest.raises(ValueError):
        store.update(c["id"], {"owner_id": client["id"]})


def test_isolamento_por_espaco(store, mem):
    a = mem.create_entity("organization", "Alfa Imóveis")
    b = mem.create_entity("organization", "Beta Clínica")
    sa = store.org.create_space("Alfa Imóveis", entity_id=a["id"], kind="client")
    sb = store.org.create_space("Beta Clínica", entity_id=b["id"], kind="client")
    one = store.create("Da Alfa", client_id=a["id"])
    two = store.create("Da Beta", client_id=b["id"])
    assert [c["id"] for c in store.list(space_id=sa["id"])] == [one["id"]]
    assert [c["id"] for c in store.list(space_id=sb["id"])] == [two["id"]]
    assert [c["id"] for c in store.list(client_id=b["id"])] == [two["id"]]
    # trocar o cliente leva o conteúdo para o espaço do novo cliente
    assert store.update(one["id"], {"client_id": b["id"]})["space_id"] == sb["id"]
    assert store.list(space_id=sa["id"]) == []


def test_visoes_da_especificacao(store):
    awaiting = store.create("Vídeo aguardando", content_type="Vídeo", publish_at="2026-12-11", script="ok",
                            stage_id=stage(store, "awaiting_approval"))
    late = store.create("Atrasado", publish_at="2026-12-08")
    today_later = store.create("Hoje à noite", publish_at="2026-12-09T20:00", script="ok")
    next_week = store.create("Semana que vem", publish_at="2026-12-16", script="ok")
    done = store.create("Já saiu", publish_at="2026-12-07", script="ok")
    store.move(done["id"], stage(store, "published"), now=NOW)

    def ids(view, **kw):
        return {c["id"] for c in store.list(view=view, now=NOW, **kw)}

    assert ids("awaiting_approval", videos_only=True) == {awaiting["id"]}
    assert ids("overdue") == {late["id"]}
    assert ids("week") == {awaiting["id"], late["id"], today_later["id"]}
    assert next_week["id"] not in ids("week")
    assert ids("no_script") == {late["id"]}
    assert ids("published") == {done["id"]}
    assert store.get(done["id"])["published_at"] == "2026-12-09T12:00"
    counts = store.counts(now=NOW)
    assert (counts["awaiting_approval"], counts["overdue"], counts["published"], counts["week"]) == (1, 1, 1, 3)
    grid = month_grid(2026, 12, store.list(now=NOW), date(2026, 12, 9))
    assert len(grid) % 7 == 0 and next(d for d in grid if d["iso"] == "2026-12-11")["items"][0]["id"] == awaiting["id"]
    assert date_text("2026-12-09T20:00") == "09/12/2026 20:00"


def test_historico_aprovacao_e_etapas_configuraveis(store):
    c = store.create("Campanha")
    custom = store.create_stage("Captação extra")
    assert [s["code"] for s in store.stages()][-2:] == [custom["code"], "published"]
    store.move_stage_order(custom["id"], -50)
    assert store.stages()[0]["id"] == custom["id"]
    store.update_stage(custom["id"], {"label": "Briefing"})
    store.move(c["id"], custom["id"])
    store.move(c["id"], stage(store, "awaiting_approval"))
    store.move(c["id"], stage(store, "review"), note="trocar trilha")
    assert store.stage_history(c["id"])[0]["note"] == "trocar trilha"
    store.move(c["id"], custom["id"])
    assert store.archive_stage(custom["id"], stage(store, "idea")) == 1
    assert store.get(c["id"])["stage_code"] == "idea"
    assert "Briefing" not in [s["label"] for s in store.stages()]
    with pytest.raises(ValueError):
        store.archive_stage(stage(store, "awaiting_approval"), stage(store, "idea"))
    with pytest.raises(ValueError):
        store.move(c["id"], "st_project_done")
    # o fluxo dos projetos não é afetado
    assert len(store.org.stages("wf_project")) == 7


def test_arquivos_por_caminho(store, mem, tmp_path):
    project = store.org.create_project("Obra")
    c = store.create("Vídeo da obra", project_id=project["id"])
    video = tmp_path / "corte final.mp4"
    video.write_bytes(b"x")
    f = store.add_file(c["id"], f'"{video}"')
    assert f["kind"] == "video" and f["exists"]
    assert store.add_file(c["id"], str(video))["id"] == f["id"]
    gone = store.add_file(c["id"], r"C:\nao\existe\roteiro.pdf")
    assert gone["kind"] == "pdf" and not gone["exists"]
    with pytest.raises(ValueError):
        store.add_file(c["id"], "solto.mp4")
    assert {x["name"] for x in store.project_files(project["id"])} == {"corte final.mp4", "roteiro.pdf"}
    store.remove_file(f["id"])
    assert video.exists() and len(store.files(c["id"])) == 1


@pytest.fixture
def tools(conn, store):
    registry = ToolRegistry()
    executor = ToolExecutor(registry, PermissionService(conn), OperationRepository(conn), EventBus())
    content_tools.register(registry, store, lambda _reason: None)

    def call(name, args, by="ai"):
        return asyncio.run(executor.execute(name, args, ToolContext(requested_by=by)))

    def undo(rec):
        asyncio.run(executor.undo(rec.operation_id))

    call.undo = undo
    return call


def test_ferramentas_da_ia_respondem_dos_dados_e_desfazem(tools, store, mem):
    mem.create_entity("organization", "California Garden")
    made = tools("criar_conteudo", {"titulo": "Reels fachada", "cliente": "California Garden", "formato": "Reels",
                                    "data_publicacao": "2020-01-10"})
    assert made.status == "done", made.error
    cid = made.result["id"]
    got = tools("consultar_conteudos", {"visao": "atrasados", "somente_videos": True})
    assert [c["titulo"] for c in got.result["conteudos"]] == ["Reels fachada"]
    assert tools("consultar_conteudos", {"visao": "sem_roteiro"}).result["total"] == 1

    moved = tools("mover_conteudo", {"conteudo": "reels fachada", "etapa": "Publicado"})
    assert moved.status == "done" and store.get(cid)["is_published"]
    tools.undo(moved)
    assert store.get(cid)["stage_code"] == "idea" and store.get(cid)["published_at"] == ""

    changed = tools("alterar_conteudo", {"conteudo": cid, "roteiro": "Abertura", "data_publicacao": ""})
    assert changed.status == "done", changed.error
    assert store.get(cid)["has_script"] and store.get(cid)["publish_at"] == ""
    tools.undo(changed)
    assert not store.get(cid)["has_script"] and store.get(cid)["publish_at"] == "2020-01-10"

    assert tools("criar_conteudo", {"titulo": "X", "cliente": "Ninguém"}).status == "failed"
    deleted = tools("excluir_conteudo", {"conteudo": cid}, by="user")
    assert deleted.status == "done" and store.list() == []
    tools.undo(deleted)
    assert [c["id"] for c in store.list()] == [cid]
    tools.undo(made)
    assert store.list() == []


def test_titulo_ambiguo_pede_confirmacao(tools, store):
    store.create("Post de Natal")
    store.create("Post de Natal")
    rec = tools("mover_conteudo", {"conteudo": "Post de Natal", "etapa": "Roteiro"})
    assert rec.status == "failed" and "mais de um" in rec.error
