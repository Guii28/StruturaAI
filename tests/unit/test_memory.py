"""Fase 3: banco da memória, resolução de entidades, versões de fatos, mesclagem e busca."""

from __future__ import annotations

import asyncio

import numpy as np
import pytest

from struturaai.core.db.connection import open_database, transaction
from struturaai.core.db.migrate import migrate
from struturaai.core.memory.extractor import Extraction, XEntity, XFact, XRelation, _lenient, worth_extracting
from struturaai.core.memory.ingest import MemoryIngestor
from struturaai.core.memory.search import HybridSearch
from struturaai.core.memory.store import LockedError, MemoryStore
from struturaai.core.memory.text import fts_query, name_similarity, normalize
from struturaai.core.memory.vectors import to_blob


@pytest.fixture
def conn(tmp_path):
    c = open_database(tmp_path / "db.sqlite")
    migrate(c, None)
    return c


@pytest.fixture
def store(conn):
    return MemoryStore(conn)


def ex(entities=(), facts=(), relations=()):
    return Extraction(relevante=True, entidades=[XEntity(nome=n, tipo=t, descricao=d) for n, t, d in entities],
                      fatos=[XFact(**f) for f in facts],
                      relacoes=[XRelation(origem=a, relacao=r, destino=b) for a, r, b in relations])


def test_texto_normalizado_e_semelhanca():
    assert normalize("  Clínica   SORRISO! ") == "clinica sorriso"
    assert name_similarity("Deivis", "deivis") == 1.0
    assert name_similarity("Deivis", "Deivis Souza") >= 0.86
    assert name_similarity("Deivis", "Marina") < 0.5
    assert fts_query("O que é a Clínica?") == '"que"* OR "clinica"*'
    assert worth_extracting("O Deivis é dono da Clínica Sorriso")
    assert not worth_extracting("ok") and not worth_extracting("bom dia")


def test_transacao_aninhada_e_atomica(conn):
    store = MemoryStore(conn)
    with pytest.raises(RuntimeError), transaction(conn):
        store.create_entity("person", "Alguém", actor="ai")
        raise RuntimeError
    assert store.list_nodes(["person"]) == []


def test_entidade_apelidos_e_busca_textual(store):
    n = store.create_entity("person", "Deivis Souza", "Dono da clínica", actor="user", aliases=["Deivis CG"])
    assert store.find_by_alias("deivis souza")[0]["id"] == n["id"]
    assert store.find_by_alias("DEIVIS cg")[0]["id"] == n["id"]
    assert [c["id"] for c in store.candidates("Deivis")] == [n["id"]]
    assert store.text_search("clinica")[0][0] == n["id"]


def test_correcao_do_usuario_trava_o_campo(store):
    n = store.create_entity("person", "Marina", actor="ai")
    store.update_node(n["id"], {"summary": "Gerente de marketing"}, actor="user")
    with pytest.raises(LockedError):
        store.update_node(n["id"], {"summary": "Outra coisa"}, actor="ai")
    assert store.node(n["id"])["summary"] == "Gerente de marketing"
    hist = store.history(n["id"])
    assert hist[0]["actor"] == "user" and hist[0]["after"] == {"summary": "Gerente de marketing"}


def test_ingest_cria_reusa_e_evita_duplicatas(store):
    ing = MemoryIngestor(store)
    r1 = ing.apply(ex([("Deivis Souza", "pessoa", "Cliente"), ("Clínica Sorriso", "empresa", "")],
                      [{"tipo": "fato", "sujeito": "Deivis Souza", "texto": "Deivis é dono da Clínica Sorriso.",
                        "chave": "", "confianca": 0.9}],
                      [("Deivis Souza", "trabalha_em", "Clínica Sorriso")]),
                   source_message_id=None, conversation_id=None, min_confidence=0.6)
    assert len(r1.entities_created) == 2 and len(r1.facts_created) == 1 and len(r1.edges_created) == 1
    # mesma pessoa citada só pelo primeiro nome, com acento diferente: nada duplicado
    r2 = ing.apply(ex([("deivis", "pessoa", "")],
                      [{"tipo": "fato", "sujeito": "deivis", "texto": "Deivis é dono da Clinica Sorriso",
                        "chave": "", "confianca": 0.8}],
                      [("Deivis", "trabalha_em", "clinica sorriso")]),
                   source_message_id=None, conversation_id=None, min_confidence=0.6)
    assert r2.entities_created == [] and r2.facts_created == [] and len(r2.facts_reinforced) == 1
    assert r2.edges_created == []
    assert len(store.list_nodes(["person"])) == 1
    deivis = store.list_nodes(["person"])[0]
    assert "deivis" in [normalize(a) for a in store.aliases(deivis["id"])]
    assert store.memories_of(deivis["id"])[0]["reinforced"] == 1


def test_confianca_baixa_nao_e_salva(store):
    r = MemoryIngestor(store).apply(
        ex(facts=[{"tipo": "fato", "sujeito": "", "texto": "Talvez o usuário goste de café.", "chave": "",
                   "confianca": 0.3}]), source_message_id=None, conversation_id=None, min_confidence=0.6)
    assert r.facts_created == [] and r.skipped_low_confidence == 1


def test_versoes_de_fato_e_prioridade_do_usuario(store):
    ing = MemoryIngestor(store)

    def tel(numero):
        return ing.apply(ex([("Ana", "pessoa", "")], [{"tipo": "contato", "sujeito": "Ana",
                                                       "texto": f"O telefone da Ana é {numero}.",
                                                       "chave": "telefone", "confianca": 0.9}]),
                         source_message_id=None, conversation_id=None, min_confidence=0.5)

    tel("1111-1111")
    r = tel("2222-2222")
    assert len(r.facts_superseded) == 1
    ana = store.find_by_alias("Ana")[0]["id"]
    ativos = store.memories_of(ana)
    assert [m["text"] for m in ativos] == ["O telefone da Ana é 2222-2222."]
    todos = store.memories_of(ana, include_inactive=True)
    assert {m["status"] for m in todos} == {"active", "superseded"}
    # o usuário corrige: a IA não sobrescreve mais, só sugere
    store.update_memory(ativos[0]["id"], {"text": "O telefone da Ana é 3333-3333."}, actor="user")
    r = tel("4444-4444")
    assert r.facts_superseded == [] and len(r.facts_suggested) == 1
    assert [m["text"] for m in store.memories_of(ana) if m["status"] == "active"] == ["O telefone da Ana é 3333-3333."]
    # aceitar a sugestão vira a versão atual
    store.review(r.facts_suggested[0], accept=True)
    assert [m["text"] for m in store.memories_of(ana) if m["status"] == "active"] == ["O telefone da Ana é 4444-4444."]


def test_nome_parecido_gera_sugestao_de_mesclagem(store):
    ing = MemoryIngestor(store)
    ing.apply(ex([("Studio Lumen", "empresa", "")]), source_message_id=None, conversation_id=None, min_confidence=0.5)
    r = ing.apply(ex([("Estudio Lumem", "empresa", "")]), source_message_id=None, conversation_id=None,
                  min_confidence=0.5)
    assert len(r.entities_created) == 1 and r.merge_suggestions == 1
    sug = store.suggestions()
    assert {sug[0]["title_a"], sug[0]["title_b"]} == {"Studio Lumen", "Estudio Lumem"}


def test_mesclar_e_desfazer(store):
    a = store.create_entity("person", "Carlos Lima", actor="user")
    b = store.create_entity("person", "Carlinhos", actor="ai")
    emp = store.create_entity("organization", "Acme", actor="user")
    store.add_edge(b["id"], emp["id"], "works_at", actor="ai")
    f = store.create_memory("fact", "Carlinhos joga futebol às quintas.", subject_id=b["id"], actor="ai")
    payload = store.merge(a["id"], b["id"], actor="user")
    assert store.relations(a["id"])[0]["other_id"] == emp["id"]
    assert store.memories_of(a["id"])[0]["id"] == f["id"]
    assert store.find_by_alias("Carlinhos")[0]["id"] == a["id"]
    store.unmerge(payload)
    assert store.relations(a["id"]) == []
    assert store.memories_of(b["id"])[0]["id"] == f["id"]
    assert store.find_by_alias("Carlinhos")[0]["id"] == b["id"]


def test_excluir_e_restaurar(store):
    p = store.create_entity("project", "Site novo", actor="user")
    store.create_memory("decision", "O site novo será feito em WordPress.", subject_id=p["id"], actor="user")
    undo = store.delete_node(p["id"], actor="user")
    assert store.list_nodes(["project"]) == [] and store.text_search("wordpress") == []
    store.restore(undo)
    assert store.list_nodes(["project"])[0]["id"] == p["id"]
    assert store.text_search("wordpress")


def test_grafo_vizinhanca_e_visao_geral(store):
    a = store.create_entity("person", "A", actor="user")
    b = store.create_entity("organization", "B", actor="user")
    c = store.create_entity("project", "C", actor="user")
    store.add_edge(a["id"], b["id"], "works_at", actor="user")
    store.add_edge(b["id"], c["id"], "responsible_for", actor="user")
    g1 = store.graph(a["id"], depth=1)
    assert {n["id"] for n in g1["nodes"]} == {a["id"], b["id"]}
    g2 = store.graph(a["id"], depth=2)
    assert {n["id"] for n in g2["nodes"]} == {a["id"], b["id"], c["id"]} and len(g2["edges"]) == 2
    overview = store.graph(None)
    assert overview["nodes"][0]["degree"] >= 1
    # relação inversa aparece com o rótulo certo do ponto de vista de B
    assert {r["label"] for r in store.relations(b["id"])} == {"emprega", "é responsável por"}


def test_desfazer_extracao(store):
    ing = MemoryIngestor(store)
    r = ing.apply(ex([("Paula", "pessoa", "")], [{"tipo": "preferencia", "sujeito": "Paula",
                                                 "texto": "Paula prefere reuniões curtas.", "chave": "",
                                                 "confianca": 0.9}]),
                  source_message_id=None, conversation_id=None, min_confidence=0.5)
    store.revert_ingest(r.to_dict())
    assert store.list_nodes(["person"]) == [] and store.text_search("reunioes") == []


class _FakeVectors:
    """Busca vetorial exata em memória (para testar a fusão sem Ollama)."""

    def __init__(self, store, table):
        self.store, self.table = store, table

    def model(self):
        return "fake"

    async def embed(self, texts, query=False):
        return [to_blob(self.table.get(t, np.zeros(4) + 0.01)) for t in texts]

    def search(self, qblob, limit=20, min_score=0.0):
        q = np.frombuffer(qblob, dtype=np.float32)
        out = []
        for nid, v in self.vecs.items():
            s = float(np.frombuffer(to_blob(v), dtype=np.float32) @ q)
            if s >= min_score:
                out.append((nid, s))
        return sorted(out, key=lambda x: -x[1])[:limit]


def test_busca_hibrida_combina_texto_significado_e_nomes(store):
    d = store.create_entity("person", "Deivis", actor="user")
    f1 = store.create_memory("preference", "Prefere reuniões pela manhã.", subject_id=d["id"], actor="user")
    f2 = store.create_memory("fact", "O orçamento anual de marketing é 50 mil.", subject_id=None, actor="user")
    vecs = _FakeVectors(store, {"quanto posso gastar com divulgação?": np.array([1, 0, 0, 0.0])})
    vecs.vecs = {f2["id"]: np.array([0.9, 0.1, 0, 0.0]), f1["id"]: np.array([0, 1, 0, 0.0])}
    hs = HybridSearch(store, vecs)
    # sem palavra em comum: só o significado encontra
    hits = asyncio.run(hs.search("quanto posso gastar com divulgação?", semantic_min=0.5))
    assert hits[0].id == f2["id"] and "significado" in hits[0].why
    # nome da pessoa na pergunta: traz os fatos dela pela vizinhança
    hits = asyncio.run(hs.search("como o Deivis gosta de trabalhar?", semantic_min=0.99))
    ids = [h.id for h in hits]
    assert d["id"] in ids and f1["id"] in ids
    block, used = asyncio.run(hs.context_for("como o Deivis gosta de trabalhar?", semantic_min=0.99))
    assert "Prefere reuniões pela manhã." in block and "[1]" in block and used


def test_extracao_tolerante_descarta_so_o_item_ruim():
    e = _lenient({"relevante": True, "entidades": [{"nome": "Ana", "tipo": "pessoa"}, {"nome": "", "tipo": "x"}],
                  "fatos": [{"texto": "Ana mora em Curitiba.", "sujeito": "Ana", "tipo": "Fato", "data": "ontem"},
                            {"texto": ""}],
                  "relacoes": [{"origem": "Ana", "relacao": "mora_em", "destino": "Curitiba"}]})
    assert [x.nome for x in e.entidades] == ["Ana"]
    assert e.fatos[0].tipo == "fato" and e.fatos[0].data == "" and len(e.fatos) == 1
    assert e.relacoes[0].relacao == "relacionado_a"


def test_mesmo_fato_mais_completo_nao_duplica(store):
    from struturaai.core.memory.ingest import same_fact

    assert same_fact("Deivis Souza é dono da Clínica Sorriso.", "Deivis Souza é dono da Clínica Sorriso, em Curitiba")
    assert not same_fact("O telefone do Deivis é 41 1111-1111.", "O telefone do Deivis é 41 2222-2222.")
    ing = MemoryIngestor(store)
    f = {"tipo": "fato", "sujeito": "Deivis", "chave": "", "confianca": 0.9}
    ing.apply(ex([("Deivis", "pessoa", "")], [{**f, "texto": "Deivis é dono da Clínica Sorriso."}]),
              source_message_id=None, conversation_id=None, min_confidence=0.5)
    r = ing.apply(ex([("Deivis", "pessoa", "")], [{**f, "texto": "Deivis é dono da Clínica Sorriso, em Curitiba."}]),
                  source_message_id=None, conversation_id=None, min_confidence=0.5)
    pid = store.find_by_alias("Deivis")[0]["id"]
    assert [m["text"] for m in store.memories_of(pid)] == ["Deivis é dono da Clínica Sorriso, em Curitiba."]
    store.revert_ingest(r.to_dict())
    assert [m["text"] for m in store.memories_of(pid)] == ["Deivis é dono da Clínica Sorriso."]
