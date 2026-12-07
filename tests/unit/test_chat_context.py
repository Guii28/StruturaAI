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
