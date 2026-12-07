import asyncio

import pytest

from struturaai.core.ai.ollama.client import OllamaClient, OllamaError, OllamaUnavailable


def run(coro):
    return asyncio.run(coro)


def test_versao_modelos_e_streaming(fake_ollama):
    async def go():
        c = OllamaClient(fake_ollama.url)
        try:
            assert (await c.version()).startswith("0.40")
            models = await c.list_models()
            assert [m.name for m in models] == ["llama3.2:3b", "qwen3:4b"]
            chunks = [ch async for ch in c.chat_stream("qwen3:4b", [{"role": "user", "content": "oi"}],
                                                       options={"temperature": 0.1})]
            assert "".join(ch.content for ch in chunks) == "Olá, eu sou o modelo de teste."
            assert chunks[-1].done and chunks[-1].output_tokens == 9
            assert (await c.show("qwen3:4b"))["context_length"] == 131072
            assert [r.name for r in await c.running_models()] == ["qwen3:4b"]
            await c.unload("qwen3:4b")
            assert await c.running_models() == []
        finally:
            await c.aclose()

    run(go())
    body = fake_ollama.requests[0]["body"]
    assert body["options"]["temperature"] == 0.1 and body["stream"] is True


def test_modelo_inexistente(fake_ollama):
    async def go():
        c = OllamaClient(fake_ollama.url)
        try:
            with pytest.raises(OllamaError, match="Modelo não encontrado"):
                async for _ in c.chat_stream("nao-existe", []):
                    pass
        finally:
            await c.aclose()

    run(go())


def test_ollama_desligado():
    async def go():
        c = OllamaClient("http://127.0.0.1:1")
        try:
            with pytest.raises(OllamaUnavailable):
                await c.version()
        finally:
            await c.aclose()

    run(go())


def test_erro_no_meio_do_stream(fake_ollama):
    fake_ollama.fail_chat_with = "CUDA out of memory"

    async def go():
        c = OllamaClient(fake_ollama.url)
        try:
            with pytest.raises(OllamaError, match="CUDA"):
                async for _ in c.chat_stream("qwen3:4b", []):
                    pass
        finally:
            await c.aclose()

    run(go())
