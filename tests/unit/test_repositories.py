import pytest

from struturaai.core.db.connection import open_database
from struturaai.core.db.migrate import migrate
from struturaai.core.repositories.conversations import ConversationRepository, NotFoundError
from struturaai.core.repositories.settings import SettingsRepository


@pytest.fixture
def conn(tmp_path):
    c = open_database(tmp_path / "db.sqlite")
    migrate(c, None)
    return c


def test_configuracoes_padrao_validacao_e_persistencia(conn, tmp_path):
    repo = SettingsRepository(conn)
    assert repo.get("ui.theme") == "system"
    repo.set_many({"ui.theme": "dark", "ollama.base_url": "http://localhost:11434/"})
    assert repo.get("ollama.base_url") == "http://localhost:11434"
    with pytest.raises(ValueError):
        repo.set_many({"ui.theme": "roxo"})
    with pytest.raises(ValueError):
        repo.set_many({"ollama.temperature": 9})
    with pytest.raises(KeyError):
        repo.set_many({"nao.existe": 1})
    # nada parcial foi gravado na tentativa inválida
    with pytest.raises(ValueError):
        repo.set_many({"ui.theme": "light", "ollama.num_ctx": 1})
    assert repo.get("ui.theme") == "dark"


def test_conversas_mensagens_e_busca_sem_acento(conn):
    repo = ConversationRepository(conn)
    c = repo.create()
    repo.add_message(c["id"], "user", "Preciso enviar a proposta ao cliente amanhã")
    repo.add_message(c["id"], "assistant", "Certo.")
    assert [m["role"] for m in repo.messages(c["id"])] == ["user", "assistant"]
    assert repo.get(c["id"])["message_count"] == 2
    hits = repo.search("amanha proposta")
    assert len(hits) == 1 and "[" in hits[0]["snippet"]


def test_titulo_do_usuario_nao_e_sobrescrito(conn):
    repo = ConversationRepository(conn)
    c = repo.create()
    assert repo.set_auto_title(c["id"], "Título automático")
    repo.rename(c["id"], "Meu título")
    assert not repo.set_auto_title(c["id"], "Outro automático")
    assert repo.get(c["id"])["title"] == "Meu título"


def test_exclusao_logica(conn):
    repo = ConversationRepository(conn)
    c = repo.create()
    repo.delete(c["id"])
    assert repo.list() == []
    with pytest.raises(NotFoundError):
        repo.get(c["id"])


def test_streams_interrompidos_sao_marcados(conn):
    repo = ConversationRepository(conn)
    c = repo.create()
    m = repo.add_message(c["id"], "assistant", "parcial", status="streaming")
    assert repo.mark_interrupted_streams() == 1
    assert repo.get_message(m["id"])["status"] == "cancelled"
