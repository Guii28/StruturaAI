"""Fase 2: Gerenciador de Inteligência, roteador, reserva, ferramentas e permissões.

Core real (processo separado, named pipe, SQLite) + Ollama simulado.
"""

from __future__ import annotations

import time

import pytest
from tests_helpers import Core

from struturaai.shared.ipc.protocol import RpcError


@pytest.fixture
def core(tmp_path, fake_ollama):
    c = Core(tmp_path / "dados")
    c.call("settings.set", {"values": {"ollama.base_url": fake_ollama.url, "ollama.default_model": "qwen3:4b"}})
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        st = c.call("ollama.status")
        if st["status"]["state"] == "connected" and st["models"]:
            break
        time.sleep(0.1)
    yield c
    c.stop()


def _send_and_wait(core, timeout=15, **params):
    r = core.call("chat.send", params)
    done = core.wait_event("chat.done", lambda d: d["stream_id"] == r["stream_id"], timeout=timeout)
    return r, done["message"]


def test_funcoes_e_status(core):
    fns = core.call("ai.functions")
    assert [f["function"] for f in fns] == ["assistant", "organization", "memory", "documents", "analysis",
                                            "summaries", "writing", "research"]
    assert all(f["status"]["state"] == "ok" and f["status"]["model"] == "qwen3:4b" for f in fns)


def test_perfil_por_funcao_e_escolha_manual(core):
    core.call("ai.profile.update", {"function": "writing", "values": {"model": "llama3.2:3b", "temperature": 0.9}})
    _, msg = _send_and_wait(core, text="Escreva um e-mail curto", function="writing")
    assert msg["function"] == "writing" and msg["routed_by"] == "manual"
    assert msg["model"] == "llama3.2:3b"
    with pytest.raises(RpcError):
        core.call("ai.profile.update", {"function": "writing", "values": {"temperature": 7}})
    with pytest.raises(RpcError):
        core.call("ai.profile.update", {"function": "inexistente", "values": {}})


def test_roteamento_automatico_pela_intencao(core, fake_ollama):
    fake_ollama.route_map = {"proposta": "writing"}
    core.call("ai.profile.update", {"function": "writing", "values": {"model": "llama3.2:3b"}})
    _, msg = _send_and_wait(core, text="Preciso de uma proposta comercial para a California Garden")
    assert msg["function"] == "writing" and msg["routed_by"] == "auto"
    assert msg["model"] == "llama3.2:3b"
    route = msg["meta"]["route"]
    assert route["confidence"] == pytest.approx(0.9) and route["router_model"] == "qwen3:4b"
    router_calls = [r for r in fake_ollama.requests if r["path"] == "/api/chat" and r["body"].get("format")]
    assert router_calls and router_calls[-1]["body"]["options"]["temperature"] == 0


def test_cumprimento_nao_usa_o_roteador(core, fake_ollama):
    _, msg = _send_and_wait(core, text="Oi, tudo bem?")
    assert msg["function"] == "assistant" and msg["routed_by"] == "rule"
    assert not [r for r in fake_ollama.requests if r["body"].get("format")]


def test_confianca_baixa_vai_para_o_assistente(core, fake_ollama):
    fake_ollama.route_function = "analysis"
    fake_ollama.route_confidence = 0.2
    _, msg = _send_and_wait(core, text="hmm talvez aquilo lá")
    assert msg["function"] == "assistant"
    assert "Confiança baixa" in msg["meta"]["route"]["reason"]


def test_roteamento_desligado(core, fake_ollama):
    core.call("settings.set", {"values": {"ai.auto_routing": False}})
    _, msg = _send_and_wait(core, text="Analise esse orçamento para mim")
    assert msg["function"] == "assistant" and msg["routed_by"] == "rule"


def test_reserva_quando_o_modelo_falha(core, fake_ollama):
    fake_ollama.fail_models = {"qwen3:4b"}
    core.call("settings.set", {"values": {"ai.fallback_model": "llama3.2:3b", "ai.auto_routing": False}})
    _, msg = _send_and_wait(core, text="Explique o que é fotossíntese")
    assert msg["status"] == "complete"
    assert msg["model"] == "llama3.2:3b"
    assert msg["meta"]["fallback"]["failed_model"] == "qwen3:4b"
    assert msg["content"] == "Olá, eu sou o modelo de teste."


def test_sem_reserva_o_erro_e_informado(core, fake_ollama):
    fake_ollama.fail_models = {"qwen3:4b"}
    core.call("settings.set", {"values": {"ai.auto_routing": False}})
    _, msg = _send_and_wait(core, text="Explique algo")
    assert msg["status"] == "error" and "memory" in msg["error"]


def test_modelo_nao_instalado_usa_reserva_do_perfil(core):
    core.call("ai.profile.update", {"function": "analysis",
                                    "values": {"model": "naoexiste:70b", "fallback_model": "llama3.2:3b"}})
    st = {f["function"]: f["status"] for f in core.call("ai.functions")}
    assert st["analysis"]["state"] == "fallback" and st["analysis"]["model"] == "llama3.2:3b"
    _, msg = _send_and_wait(core, text="Analise isto", function="analysis")
    assert msg["model"] == "llama3.2:3b" and "reserva" in msg["meta"]["fallback"]["reason"]


def test_troca_de_funcao_mantem_o_historico(core, fake_ollama):
    core.call("ai.profile.update", {"function": "writing", "values": {"model": "llama3.2:3b"}})
    r, _ = _send_and_wait(core, text="Meu cliente se chama Deivis", function="assistant")
    _send_and_wait(core, text="Escreva uma mensagem para ele", function="writing",
                   conversation_id=r["conversation_id"])
    last = [x for x in fake_ollama.requests if x["path"] == "/api/chat" and x["body"].get("stream")][-1]
    contents = [m["content"] for m in last["body"]["messages"]]
    assert last["body"]["model"] == "llama3.2:3b"
    assert "Meu cliente se chama Deivis" in contents


def test_teste_de_funcao(core):
    res = core.call("ai.test", {"function": "summaries"}, timeout=30)
    assert res["ok"] and res["model"] == "qwen3:4b"
    fn = next(f for f in core.call("ai.functions") if f["function"] == "summaries")
    assert fn["profile"]["last_test_ok"] is True


# ---------------------------------------------------------------------- ferramentas e permissões
def _enable_tools(core, fake):
    fake.tool_models = {"qwen3:4b"}
    core.call("settings.set", {"values": {"ai.auto_routing": False}})
    core.call("ollama.refresh")  # o digest do modelo muda, então as capacidades são lidas de novo
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        st = core.call("ollama.status")
        caps = {m["name"]: m.get("capabilities") for m in st["models"]}
        if "tools" in (caps.get("qwen3:4b") or []):
            return
        time.sleep(0.1)
    raise AssertionError("capacidades não atualizadas")


def test_ferramenta_permitida_com_auditoria_e_desfazer(core, fake_ollama):
    _enable_tools(core, fake_ollama)
    fake_ollama.tool_calls_queue = [{"name": "renomear_conversa", "arguments": {"titulo": "Projeto X"}}]
    r, msg = _send_and_wait(core, text="Renomeie esta conversa para Projeto X")
    assert msg["meta"]["tools"][0]["status"] == "done"
    conv = next(c for c in core.call("conversations.list") if c["id"] == r["conversation_id"])
    assert conv["title"] == "Projeto X"
    tool_msgs = [m for m in fake_ollama.requests[-1]["body"]["messages"] if m["role"] == "tool"]
    assert tool_msgs and "Projeto X" in tool_msgs[0]["content"]
    op = core.call("actions.list")[0]
    assert op["tool"] == "renomear_conversa" and op["requested_by"] == "ai" and op["can_undo"]
    core.call("actions.undo", {"operation_id": op["id"]})
    conv = next(c for c in core.call("conversations.list") if c["id"] == r["conversation_id"])
    assert conv["title"] == "Renomeie esta conversa para Projeto X"
    assert core.call("actions.list")[0]["undone_at"]


def test_exclusao_exige_confirmacao(core, fake_ollama):
    other = core.call("conversations.create", {"title": "Conversa antiga"})
    _enable_tools(core, fake_ollama)
    fake_ollama.tool_calls_queue = [{"name": "excluir_conversa", "arguments": {"conversa_id": other["id"]}}]
    r = core.call("chat.send", {"text": "Exclua a conversa antiga"})
    ask = core.wait_event("action.confirm_required")
    assert ask["operation"]["label"] == "Excluir a conversa “Conversa antiga”"
    assert [o["id"] for o in core.call("actions.pending")] == [ask["operation"]["id"]]
    assert any(c["id"] == other["id"] for c in core.call("conversations.list"))  # nada antes do clique
    core.call("actions.decide", {"operation_id": ask["operation"]["id"], "approve": True})
    core.wait_event("chat.done", lambda d: d["stream_id"] == r["stream_id"])
    assert not any(c["id"] == other["id"] for c in core.call("conversations.list"))
    op = core.call("actions.list")[0]
    assert op["decision"] == "confirmed" and op["status"] == "done"
    core.call("actions.undo", {"operation_id": op["id"]})
    assert any(c["id"] == other["id"] for c in core.call("conversations.list"))


def test_recusa_e_bloqueio(core, fake_ollama):
    other = core.call("conversations.create", {"title": "Manter"})
    _enable_tools(core, fake_ollama)
    fake_ollama.tool_calls_queue = [{"name": "excluir_conversa", "arguments": {"conversa_id": other["id"]}}]
    r = core.call("chat.send", {"text": "Exclua"})
    ask = core.wait_event("action.confirm_required")
    core.call("actions.decide", {"operation_id": ask["operation"]["id"], "approve": False})
    done = core.wait_event("chat.done", lambda d: d["stream_id"] == r["stream_id"])
    assert done["message"]["meta"]["tools"][0]["status"] == "denied"
    assert any(c["id"] == other["id"] for c in core.call("conversations.list"))

    core.call("permissions.set", {"category": "excluir_dados", "mode": "block"})
    fake_ollama.tool_calls_queue = [{"name": "excluir_conversa", "arguments": {"conversa_id": other["id"]}}]
    _, msg = _send_and_wait(core, text="Exclua de novo", conversation_id=r["conversation_id"])
    assert msg["meta"]["tools"][0]["status"] == "blocked"
    assert any(c["id"] == other["id"] for c in core.call("conversations.list"))
    perms = {p["code"]: p for p in core.call("permissions.list")}
    assert perms["excluir_dados"]["mode"] == "block" and perms["excluir_dados"]["available"]
    assert perms["comandos_windows"]["mode"] == "block" and not perms["comandos_windows"]["available"]


def test_interromper_durante_confirmacao_nao_executa(core, fake_ollama):
    other = core.call("conversations.create", {"title": "Fica"})
    _enable_tools(core, fake_ollama)
    fake_ollama.tool_calls_queue = [{"name": "excluir_conversa", "arguments": {"conversa_id": other["id"]}}]
    r = core.call("chat.send", {"text": "Exclua"})
    core.wait_event("action.confirm_required")
    core.call("chat.cancel", {"stream_id": r["stream_id"]})
    done = core.wait_event("chat.done", lambda d: d["stream_id"] == r["stream_id"])
    assert done["message"]["status"] == "cancelled"
    assert any(c["id"] == other["id"] for c in core.call("conversations.list"))
    assert core.call("actions.list")[0]["decision"] == "denied"


def test_ferramenta_inexistente_ou_argumento_invalido(core, fake_ollama):
    _enable_tools(core, fake_ollama)
    fake_ollama.tool_calls_queue = [{"name": "apagar_disco", "arguments": {}},
                                    {"name": "renomear_conversa", "arguments": {"titulo": ""}}]
    _, msg = _send_and_wait(core, text="Faça algo")
    assert [t["status"] for t in msg["meta"]["tools"]] == ["invalid", "invalid"]
    assert msg["status"] == "complete"


def test_acoes_do_usuario_sao_auditadas_e_desfeitas(core):
    conv = core.call("conversations.create", {"title": "Rascunho"})
    core.call("conversations.rename", {"id": conv["id"], "title": "Rascunho final"})
    res = core.call("conversations.delete", {"id": conv["id"]})
    ops = core.call("actions.list")
    assert [o["tool"] for o in ops[:2]] == ["excluir_conversa", "renomear_conversa"]
    assert all(o["requested_by"] == "user" for o in ops[:2])
    core.call("actions.undo", {"operation_id": res["operation_id"]})
    restored = next(c for c in core.call("conversations.list") if c["id"] == conv["id"])
    assert restored["title"] == "Rascunho final"
    with pytest.raises(RpcError):
        core.call("actions.undo", {"operation_id": res["operation_id"]})  # não desfaz duas vezes


def _chats(fake):
    return [x["body"] for x in fake.requests if x["path"] == "/api/chat" and x["body"].get("stream")]


PEDIDO = ("Adicione a tarefa de entregar o vídeo amanhã ao meio-dia, sobre o projeto do diretor da escola, "
          "e me lembre de revisar antes")


def test_pedido_com_todas_as_ferramentas_cabe_no_contexto(core, fake_ollama):
    """O caso real: 'Organização' com as ~40 ferramentas e num_ctx 8192 estourava o contexto e caía na reserva."""
    fake_ollama.tool_models = {"qwen3:4b", "llama3.2:3b"}
    core.call("ollama.refresh")
    core.call("settings.set", {"values": {"ai.fallback_model": "llama3.2:3b"}})
    fake_ollama.tool_calls_queue = [{"name": "criar_tarefa", "arguments": {"titulo": "Entregar o vídeo"}}]
    _, msg = _send_and_wait(core, text=PEDIDO, function="organization")
    assert msg["status"] == "complete", msg.get("error")
    assert msg["model"] == "qwen3:4b" and "fallback" not in msg["meta"]
    assert msg["meta"]["tools"][0]["name"] == "criar_tarefa" and msg["meta"]["tools"][0]["status"] == "done"
    groups = core.call("tasks.list", {"view": "open"})["groups"]
    assert "Entregar o vídeo" in str(groups)
    body = _chats(fake_ollama)[-1]
    assert body["options"]["num_ctx"] > 8192                     # aumentou sozinho para caber
    assert fake_ollama.prompt_tokens(body) < body["options"]["num_ctx"]
    assert len(body["tools"]) > 30                               # "Organização" recebe todas


def test_conversa_geral_recebe_poucas_ferramentas(core, fake_ollama):
    fake_ollama.tool_models = {"qwen3:4b"}
    core.call("ollama.refresh")
    _, msg = _send_and_wait(core, text="Explique o que é fotossíntese", function="writing")
    assert msg["status"] == "complete"
    body = _chats(fake_ollama)[-1]
    assert {t["function"]["name"] for t in body["tools"]} <= {"buscar_memoria", "buscar_conversas",
                                                               "consultar_conteudos", "listar_conversas",
                                                               "listar_projetos", "listar_tarefas",
                                                               "obter_cadastro", "ver_agenda", "salvar_memoria",
                                                               "corrigir_memoria"}
    assert body["options"]["num_ctx"] == 8192                    # sem necessidade, não mexe


def test_modelo_de_contexto_pequeno_recebe_so_o_essencial(core, fake_ollama):
    fake_ollama.tool_models = {"qwen3:4b"}
    fake_ollama.ctx_max = {"qwen3:4b": 8192}                     # não dá para aumentar
    core.call("ollama.refresh")
    _, msg = _send_and_wait(core, text=PEDIDO, function="organization")
    assert msg["status"] == "complete", msg.get("error")
    body = _chats(fake_ollama)[-1]
    assert body["options"]["num_ctx"] == 8192
    names = {t["function"]["name"] for t in body["tools"]}
    assert "criar_tarefa" in names and "criar_conteudo" not in names


def test_estouro_de_contexto_nao_cai_na_reserva(core, fake_ollama):
    fake_ollama.tool_models = {"qwen3:4b", "llama3.2:3b"}
    fake_ollama.chars_per_token = 0.5                            # nada cabe: simula um modelo sem memória
    core.call("ollama.refresh")
    core.call("settings.set", {"values": {"ai.fallback_model": "llama3.2:3b"}})
    _, msg = _send_and_wait(core, text=PEDIDO, function="organization")
    assert msg["status"] == "error"
    assert "maiores do que o modelo 'qwen3:4b' consegue ler" in msg["error"]
    models = [b["model"] for b in _chats(fake_ollama)]
    assert models == ["qwen3:4b", "qwen3:4b"]                    # tentou de novo enxuto, sem trocar de modelo
    assert len(_chats(fake_ollama)[-1]["tools"]) <= 14


def test_ia_que_diz_que_fez_sem_fazer_e_cobrada_uma_vez(core, fake_ollama):
    fake_ollama.tool_models = {"qwen3:4b"}
    core.call("ollama.refresh")
    fake_ollama.reply_words = ["Criei", " a", " tarefa", "."]
    fake_ollama.tools_only_after = "Mensagem do sistema StruturaAI"
    fake_ollama.tool_calls_queue = [{"name": "criar_tarefa", "arguments": {"titulo": "Ligar para o Angelo"}}]
    _, msg = _send_and_wait(core, text="Crie a tarefa de ligar para o Angelo", function="organization")
    assert msg["status"] == "complete"
    assert [t["name"] for t in msg["meta"]["tools"]] == ["criar_tarefa"]
    assert msg["content"] == "Criei a tarefa."            # a frase falsa do 1º passo foi apagada
    assert "Ligar para o Angelo" in str(core.call("tasks.list", {"view": "open"})["groups"])


def test_ia_que_insiste_sem_fazer_recebe_aviso(core, fake_ollama):
    fake_ollama.tool_models = {"qwen3:4b"}
    core.call("ollama.refresh")
    fake_ollama.reply_words = ["Criei", " a", " tarefa", "."]
    _, msg = _send_and_wait(core, text="Crie a tarefa de ligar para o Angelo", function="organization")
    assert msg["content"].startswith("Criei a tarefa.") and "nenhuma ação foi executada" in msg["content"]
    assert msg["content"].count("Criei a tarefa.") == 1
