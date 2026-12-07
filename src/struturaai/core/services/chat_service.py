"""Conversas com streaming, interrupção e persistência.

Os dados da conversa não dependem do modelo: trocar de modelo no meio da conversa
mantém todo o histórico, que é reenviado ao novo modelo.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from struturaai.core.ai.ollama.client import OllamaError, OllamaUnavailable
from struturaai.core.events import EventBus
from struturaai.core.repositories.conversations import DEFAULT_TITLE, ConversationRepository
from struturaai.core.repositories.settings import SettingsRepository
from struturaai.core.services.ollama_service import OllamaService
from struturaai.shared.ipc import protocol as p

log = logging.getLogger(__name__)

DELTA_INTERVAL_S = 0.04      # agrupa pedaços para não inundar a interface
PERSIST_INTERVAL_S = 2.0     # salva o texto parcial periodicamente (segurança contra quedas)
CHARS_PER_TOKEN = 3.5        # estimativa conservadora para português


def estimate_tokens(text: str) -> int:
    return int(len(text) / CHARS_PER_TOKEN) + 4


def build_context(system_prompt: str, history: list[dict[str, Any]], num_ctx: int) -> list[dict[str, str]]:
    """Mensagens enviadas ao modelo, cortando as mais antigas para caber no contexto.

    Reserva 25% do contexto (mín. 512 tokens) para a resposta. A última mensagem do usuário
    sempre entra. Mensagens com erro ficam de fora; respostas interrompidas entram com o que
    foi gerado.
    """
    budget = num_ctx - max(512, num_ctx // 4)
    msgs: list[dict[str, str]] = []
    used = estimate_tokens(system_prompt) if system_prompt else 0
    usable = [m for m in history if m["role"] in ("user", "assistant") and m["status"] != "error"
              and m["content"].strip()]
    for m in reversed(usable):
        cost = estimate_tokens(m["content"])
        if msgs and used + cost > budget:
            break
        msgs.append({"role": m["role"], "content": m["content"]})
        used += cost
    msgs.reverse()
    if system_prompt:
        msgs.insert(0, {"role": "system", "content": system_prompt})
    return msgs


class ChatService:
    def __init__(self, bus: EventBus, conversations: ConversationRepository,
                 settings: SettingsRepository, ollama: OllamaService) -> None:
        self._bus = bus
        self._conv = conversations
        self._settings = settings
        self._ollama = ollama
        self._streams: dict[str, asyncio.Task] = {}

    @property
    def active_streams(self) -> list[str]:
        return list(self._streams)

    async def send(self, params: dict[str, Any]) -> dict[str, Any]:
        text = str(params.get("text", "")).strip()
        if not text:
            raise p.RpcError(p.INVALID_PARAMS, "A mensagem está vazia")
        cfg = self._settings.get_all()
        model = str(params.get("model") or cfg["ollama.default_model"] or "")
        if not model:
            raise p.RpcError(p.APP_ERROR, "Nenhum modelo selecionado. Escolha um modelo do Ollama.")
        if self._ollama.state != "connected":
            raise p.RpcError(p.OLLAMA_UNAVAILABLE, self._ollama.error or "O Ollama não está conectado")
        if not self._ollama.has_model(model):
            raise p.RpcError(p.APP_ERROR, f"O modelo '{model}' não está instalado no Ollama")
        if not self._ollama.can_chat(model):
            raise p.RpcError(p.APP_ERROR, f"O modelo '{model}' não conversa (é um modelo de embeddings)")

        cid = params.get("conversation_id")
        if cid:
            conv = self._conv.get(cid)
        else:
            conv = self._conv.create()
            cid = conv["id"]
        if any(t for sid, t in self._streams.items() if sid.startswith(cid)):
            raise p.RpcError(p.APP_ERROR, "Aguarde a resposta atual terminar ou interrompa-a")

        user_msg = self._conv.add_message(cid, "user", text)
        if conv["title"] == DEFAULT_TITLE and conv["message_count"] == 0:
            if self._conv.set_auto_title(cid, text):
                self._bus.emit("conversation.changed", {"conversation": self._conv.get(cid)})
        assistant = self._conv.add_message(cid, "assistant", "", status="streaming", model=model)
        stream_id = f"{cid}:{assistant['id']}"
        history = self._conv.messages(cid)[:-1]
        messages = build_context(cfg["chat.system_prompt"], history, cfg["ollama.num_ctx"])
        options = {"temperature": cfg["ollama.temperature"], "top_p": cfg["ollama.top_p"],
                   "num_ctx": cfg["ollama.num_ctx"]}
        keep_alive = f"{cfg['ollama.keep_alive_minutes']}m"
        task = asyncio.get_running_loop().create_task(
            self._run(stream_id, cid, assistant["id"], model, messages, options, keep_alive))
        self._streams[stream_id] = task
        task.add_done_callback(lambda _t: self._streams.pop(stream_id, None))
        self._bus.emit("conversation.changed", {"conversation": self._conv.get(cid)})
        return {"stream_id": stream_id, "conversation_id": cid,
                "user_message": user_msg, "assistant_message": assistant}

    async def cancel(self, params: dict[str, Any]) -> dict[str, Any]:
        sid = str(params.get("stream_id", ""))
        task = self._streams.get(sid)
        if task is None:
            return {"cancelled": False}
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        return {"cancelled": True}

    async def cancel_all(self) -> None:
        for sid in list(self._streams):
            await self.cancel({"stream_id": sid})

    async def _run(self, stream_id: str, cid: str, mid: str, model: str,
                   messages: list[dict[str, str]], options: dict[str, Any], keep_alive: str) -> None:
        content: list[str] = []
        thinking: list[str] = []
        pending, pending_thinking = [], []
        last_emit = last_persist = time.monotonic()
        started = time.monotonic()
        tokens_in = tokens_out = None
        status, error = "complete", None
        self._bus.emit("chat.started", {"stream_id": stream_id, "conversation_id": cid,
                                        "message_id": mid, "model": model})
        agen = self._ollama.client.chat_stream(model, messages, options=options, keep_alive=keep_alive)
        try:
            async for chunk in agen:
                if chunk.content:
                    content.append(chunk.content)
                    pending.append(chunk.content)
                if chunk.thinking:
                    thinking.append(chunk.thinking)
                    pending_thinking.append(chunk.thinking)
                if chunk.done:
                    tokens_in, tokens_out = chunk.prompt_tokens, chunk.output_tokens
                now = time.monotonic()
                if (pending or pending_thinking) and (now - last_emit >= DELTA_INTERVAL_S or chunk.done):
                    self._emit_delta(stream_id, cid, mid, pending, pending_thinking)
                    pending, pending_thinking = [], []
                    last_emit = now
                if now - last_persist >= PERSIST_INTERVAL_S:
                    self._conv.update_message(mid, content="".join(content))
                    last_persist = now
        except asyncio.CancelledError:
            status = "cancelled"
        except OllamaUnavailable as exc:
            status, error = "error", str(exc)
            self._ollama.wake()
        except OllamaError as exc:
            status, error = "error", str(exc)
        except Exception as exc:  # noqa: BLE001
            log.exception("falha inesperada no streaming")
            status, error = "error", f"Erro inesperado: {type(exc).__name__}"
        finally:
            try:
                await agen.aclose()  # fecha a conexão HTTP: o Ollama para de gerar
            except Exception:  # noqa: BLE001
                pass
            if pending or pending_thinking:
                self._emit_delta(stream_id, cid, mid, pending, pending_thinking)
            meta = {"duration_ms": int((time.monotonic() - started) * 1000)}
            if thinking:
                meta["thinking"] = "".join(thinking)
            final = self._conv.update_message(
                mid, content="".join(content), status=status, error=error,
                token_in=tokens_in, token_out=tokens_out, meta=meta)
            log.info("resposta %s: status=%s tokens_out=%s duração=%sms", mid, status, tokens_out,
                     meta["duration_ms"])
            self._bus.emit("chat.done", {"stream_id": stream_id, "conversation_id": cid, "message": final})
            self._bus.emit("conversation.changed", {"conversation": self._conv.get(cid)})

    def _emit_delta(self, stream_id: str, cid: str, mid: str, content: list[str], thinking: list[str]) -> None:
        self._bus.emit("chat.delta", {"stream_id": stream_id, "conversation_id": cid, "message_id": mid,
                                      "content": "".join(content), "thinking": "".join(thinking)})
