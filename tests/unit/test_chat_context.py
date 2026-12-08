from struturaai.core.services.chat_service import build_context, estimate_tokens


def _m(role, content, status="complete"):
    return {"role": role, "content": content, "status": status}


def test_contexto_mantem_mensagens_recentes_e_corta_antigas():
    history = [_m("user", "a" * 3500), _m("assistant", "b" * 3500), _m("user", "pergunta final")]
    msgs = build_context("sistema", history, num_ctx=2048)
    assert msgs[0]["role"] == "system"
    assert msgs[-1]["content"] == "pergunta final"
    assert sum(estimate_tokens(m["content"]) for m in msgs) <= 2048 - 512


def test_contexto_ignora_erros_e_vazios():
    history = [_m("user", "oi"), _m("assistant", "", "cancelled"), _m("assistant", "x", "error"),
               _m("user", "de novo")]
    msgs = build_context("", history, num_ctx=8192)
    assert [m["content"] for m in msgs] == ["oi", "de novo"]


def test_ultima_mensagem_sempre_entra_mesmo_grande():
    msgs = build_context("", [_m("user", "z" * 100000)], num_ctx=1024)
    assert len(msgs) == 1


def test_contexto_cresce_em_degraus_ate_o_maximo_do_modelo():
    from struturaai.core.services.chat_service import ANSWER_RESERVE, plan_context

    assert plan_context(3000, 100, 8192, 131072) == 8192                 # cabe: não mexe
    assert plan_context(8000, 100, 8192, 131072) == 12288                # 8000+100+reserva → próximo degrau
    assert plan_context(40000, 100, 8192, 131072) == 32768               # teto automático
    assert plan_context(9000, 100, 8192, 8192) == 8192                   # o modelo não aceita mais
    assert plan_context(1000, 0, 16384, 4096) == 4096                    # configurado acima do máximo
    assert ANSWER_RESERVE >= 1024


def test_estouro_de_contexto_e_reconhecido():
    from struturaai.core.ai.ollama.client import OllamaError
    from struturaai.core.services.chat_service import is_context_error

    assert is_context_error(OllamaError("Ollama respondeu 400: the prompt is longer than the context length "
                                        "currently available to the model"))
    assert not is_context_error(OllamaError("model requires more system memory than is available"))
