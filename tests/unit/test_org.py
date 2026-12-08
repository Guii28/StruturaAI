"""Fase 4: setores, espaços, cadastros, campos personalizados, projetos e isolamento entre clientes."""

from __future__ import annotations

import asyncio

import pytest

from struturaai.core.db.connection import open_database
from struturaai.core.db.migrate import migrate
from struturaai.core.memory.extractor import Extraction, XEntity, XFact
from struturaai.core.memory.ingest import MemoryIngestor
from struturaai.core.memory.search import HybridSearch, Scope
from struturaai.core.memory.store import LockedError, MemoryStore
from struturaai.core.org.store import DuplicateError, OrgStore, contact_key, guess_contact_kind


class _NoVectors:
    def model(self):
        return None


@pytest.fixture
def conn(tmp_path):
    c = open_database(tmp_path / "db.sqlite")
    migrate(c, None)
    return c


@pytest.fixture
def mem(conn):
    return MemoryStore(conn)


@pytest.fixture
def org(mem):
    return OrgStore(mem)


def test_linhas_tipadas_criadas_para_cadastros_da_memoria(mem, org, conn):
    p = mem.create_entity("person", "Deivis Souza", actor="ai")
    o = mem.create_entity("organization", "Clínica Sorriso", actor="ai")
    pr = mem.create_entity("project", "Site novo", actor="ai")
    assert conn.execute("SELECT 1 FROM person WHERE node_id=?", (p["id"],)).fetchone()
    assert conn.execute("SELECT 1 FROM organization WHERE node_id=?", (o["id"],)).fetchone()
    proj = org.project(pr["id"])
    assert proj["stage_label"] == "Planejamento" and proj["priority"] == "normal"


def test_setores_sem_duplicar_e_exclusao_preserva_espacos(org):
    s = org.create_sector("Empresas que atendo")
    with pytest.raises(DuplicateError):
        org.create_sector("empresas que ATENDO")
    sp = org.create_space("California Garden", sector_id=s["id"], kind="client")
    assert org.sectors()[0]["spaces"] == 1
    payload = org.delete_sector(s["id"])
    assert org.space(sp["id"])["sector_id"] is None
    org.restore_sector(payload)
    assert org.space(sp["id"])["sector_id"] == s["id"]


def test_espaco_duplicado_e_parecido(org, mem):
    cg = mem.create_entity("organization", "California Garden")
    sp = org.create_space("California Garden", kind="client", entity_id=cg["id"])
    with pytest.raises(DuplicateError) as e:
        org.create_space("california garden")
    assert e.value.existing["id"] == sp["id"] and not e.value.similar
    with pytest.raises(DuplicateError):  # mesma entidade, outro nome
        org.create_space("CG", entity_id=cg["id"])
    with pytest.raises(DuplicateError) as e2:
        org.create_space("California Garden Imóveis", allow_similar=False)
    assert e2.value.similar


def test_contatos_sem_duplicar_principal_e_trava_do_usuario(org):
    d = org.create_contact_entity("person", "Deivis", contacts=[{"value": "(41) 99876-5432"}])
    assert d["contacts"][0]["kind"] == "phone"
    same = org.add_contact_point(d["id"], "phone", "41 998765432")
    assert not same["new"]
    new = org.add_contact_point(d["id"], "phone", "(41) 91111-2222", actor="ai")
    phones = [c for c in org.contact_points(d["id"]) if c["kind"] == "phone"]
    assert len(phones) == 2 and next(c for c in phones if c["is_primary"])["id"] == new["id"]
    user_cp = next(c for c in phones if c["created_by"] == "user")
    with pytest.raises(LockedError):
        org.update_contact_point(user_cp["id"], {"value": "000"}, actor="ai")
    assert org.contacts_list(query="deiv")[0]["phone"] == "(41) 91111-2222"
    assert contact_key("phone", "+55 (41) 99876-5432") == contact_key("phone", "41998765432")
    assert guess_contact_kind("a@b.com") == "email" and guess_contact_kind("www.x.com") == "site"


def test_cadastro_editado_pelo_usuario_nao_e_sobrescrito_pela_ia(org):
    o = org.create_contact_entity("organization", "Lumen", category="Fornecedor")
    org.update_contact_entity(o["id"], {"category": "Cliente", "is_client": True})
    with pytest.raises(LockedError):
        org.update_contact_entity(o["id"], {"category": "Outro"}, actor="ai")
    assert org.contact_detail_basic(o["id"])["is_client"] is True
    assert [c["title"] for c in org.contacts_list(clients_only=True)] == ["Lumen"]


def test_campos_personalizados(org):
    o = org.create_contact_entity("organization", "Lumen")
    f = org.create_field_def("organization", "CNPJ")
    n = org.create_field_def("organization", "Funcionários", "number")
    c = org.create_field_def("organization", "Plano", "choice", ["Básico", "Pro"])
    org.set_field_value(o["id"], f["id"], "12.345.678/0001-90")
    org.set_field_value(o["id"], n["id"], "12")
    org.set_field_value(o["id"], c["id"], "Pro")
    vals = {v["label"]: v["value"] for v in org.field_values(o["id"])}
    assert vals == {"CNPJ": "12.345.678/0001-90", "Funcionários": 12, "Plano": "Pro"}
    with pytest.raises(ValueError):
        org.set_field_value(o["id"], c["id"], "Ouro")
    with pytest.raises(ValueError):
        org.create_field_def("organization", "cnpj")
    p = org.create_contact_entity("person", "Ana")
    with pytest.raises(ValueError):
        org.set_field_value(p["id"], f["id"], "x")


def test_projetos_status_filtros_e_kanban(org):
    cli = org.create_contact_entity("organization", "Clínica Sorriso", is_client=True)
    ana = org.create_contact_entity("person", "Ana")
    stages = org.stages()
    assert [s["label"] for s in stages] == ["Planejamento", "Não iniciado", "Em andamento", "Aguardando terceiros",
                                            "Em aprovação", "Concluído", "Arquivado"]
    a = org.create_project("Site", client_id=cli["id"], due_date="2026-12-20", priority="high",
                           responsible_ids=[ana["id"]])
    b = org.create_project("Logo", due_date="2026-12-10")
    with pytest.raises(ValueError):
        org.create_project("X", start_date="2026-12-10", due_date="2026-12-01")
    assert [p["title"] for p in org.projects(sort="due")] == ["Logo", "Site"]
    assert [p["title"] for p in org.projects(client_id=cli["id"])] == ["Site"]
    assert [p["title"] for p in org.projects(responsible_id=ana["id"])] == ["Site"]
    done = org.find_stage("concluido")
    org.update_project(b["id"], {"stage_id": done["id"]})
    assert [p["title"] for p in org.projects(include_done=False)] == ["Site"]
    hist = org.mem.history(b["id"])
    assert any((h["after"] or {}).get("status") == "Concluído" for h in hist)
    assert org.projects_of(cli["id"])[0]["id"] == a["id"]
    # status configuráveis
    new = org.create_stage("Em teste")
    org.update_project(a["id"], {"stage_id": new["id"]})
    moved = org.archive_stage(new["id"], stages[2]["id"])
    assert moved == 1 and org.project(a["id"])["stage_label"] == "Em andamento"
    org.update_project(a["id"], {"client_id": None, "responsible_ids": []})
    assert org.project(a["id"])["client_id"] is None and not org.project(a["id"])["responsibles"]


def _ingest(mem, ents, facts, space_id):
    ex = Extraction(relevante=True, entidades=[XEntity(nome=n, tipo=t) for n, t in ents],
                    fatos=[XFact(**f) for f in facts])
    return MemoryIngestor(mem).apply(ex, source_message_id=None, conversation_id=None, min_confidence=0.5,
                                     space_id=space_id)


def test_separacao_de_contexto_entre_clientes(mem, org):
    a_org = mem.create_entity("organization", "California Garden")
    b_org = mem.create_entity("organization", "Clínica Sorriso")
    a = org.create_space("California Garden", kind="client", entity_id=a_org["id"])
    b = org.create_space("Clínica Sorriso", kind="client", entity_id=b_org["id"])
    _ingest(mem, [("Deivis", "pessoa")], [{"sujeito": "", "texto": "Entrega pendente: vídeo institucional da "
                                                                    "California Garden até sexta."}], a["id"])
    _ingest(mem, [("Marta", "pessoa")], [{"sujeito": "", "texto": "Entrega pendente: catálogo de clareamento "
                                                                   "para a Clínica Sorriso."}], b["id"])
    deivis = mem.find_by_alias("Deivis")[0]
    assert deivis["id"] in org.scope_ids(a["id"]) and deivis["id"] not in org.scope_ids(b["id"])
    hs = HybridSearch(mem, _NoVectors())
    scope_a = Scope(a["id"], org.scope_ids(a["id"]), "California Garden")
    texts = [h.text for h in asyncio.run(hs.search("entregas pendentes", scope=scope_a))]
    assert any("vídeo institucional" in t for t in texts)
    assert not any("catálogo" in t for t in texts)
    block, _ = asyncio.run(hs.context_for("Quais são as entregas pendentes?", scope=scope_a))
    assert "California Garden" in block and "catálogo" not in block
    # busca transversal (sem escopo) encontra as duas
    texts = [h.text for h in asyncio.run(hs.search("entregas pendentes"))]
    assert any("catálogo" in t for t in texts) and any("vídeo" in t for t in texts)
    # a mesma pessoa pode estar em dois espaços: os fatos de cada espaço continuam separados
    org.add_to_space(b["id"], deivis["id"])
    scope_b = Scope(b["id"], org.scope_ids(b["id"]))
    texts = [h.text for h in asyncio.run(hs.search("entregas pendentes", scope=scope_b))]
    assert not any("vídeo" in t for t in texts)


def test_sugestao_de_espaco(org, mem):
    p = mem.create_entity("project", "Campanha de Natal", actor="ai")
    assert org.suggest_space(p["id"], "project", "Citado na conversa")
    assert not org.suggest_space(p["id"], "project", "de novo")
    assert org.space_suggestions()[0]["title"] == "Campanha de Natal"
    org.create_space("Campanha de Natal", kind="project", entity_id=p["id"])
    assert org.space_suggestions() == []


def test_mesclar_cadastros_leva_projetos_contatos_e_espaco(mem, org, conn):
    a = org.create_contact_entity("organization", "Clínica Sorriso", contacts=[{"value": "contato@sorriso.com"}])
    b = org.create_contact_entity("organization", "Clinica Sorriso Ltda", contacts=[{"value": "(41) 3333-4444"}])
    p = org.create_project("Site", client_id=b["id"])
    sp = org.create_space("Sorriso", kind="client", entity_id=b["id"])
    payload = mem.merge(a["id"], b["id"], actor="user")
    assert org.project(p["id"])["client_id"] == a["id"]
    assert {c["value"] for c in org.contact_points(a["id"])} >= {"contato@sorriso.com", "(41) 3333-4444"}
    assert org.space(sp["id"])["entity_id"] == a["id"]
    mem.unmerge(payload)
    assert org.project(p["id"])["client_id"] == b["id"]
    assert org.space(sp["id"])["entity_id"] == b["id"]
    assert [c["value"] for c in org.contact_points(b["id"])] == ["(41) 3333-4444"]
