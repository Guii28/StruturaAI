"""Cliente HTTP assíncrono da API do Ollama.

Endpoints usados: /api/version, /api/tags, /api/ps, /api/show, /api/embed, /api/chat (streaming NDJSON ou
resposta única, com ferramentas e saída estruturada por JSON Schema) e /api/generate (apenas para
descarregar um modelo da memória com keep_alive=0).
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import httpx
import orjson

log = logging.getLogger(__name__)


class OllamaError(Exception):
    """Erro devolvido pelo Ollama (modelo inexistente, parâmetro inválido...)."""


class OllamaUnavailable(OllamaError):
    """Não foi possível conectar ao servidor do Ollama."""


@dataclass
class ModelInfo:
    name: str
    size: int = 0
    modified_at: str = ""
    family: str = ""
    parameter_size: str = ""
    quantization: str = ""
    digest: str = ""

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


@dataclass
class RunningModel:
    name: str
    size_vram: int = 0
    expires_at: str = ""
    context_length: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


@dataclass
class ChatChunk:
    content: str = ""
    thinking: str = ""
    done: bool = False
    done_reason: str | None = None
    prompt_tokens: int | None = None
    output_tokens: int | None = None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)


class OllamaClient:
    def __init__(self, base_url: str, timeout_s: float = 300.0,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._timeout = httpx.Timeout(connect=5.0, read=timeout_s, write=30.0, pool=10.0)
        self._client = httpx.AsyncClient(base_url=self.base_url, timeout=self._timeout, transport=transport)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _request(self, method: str, path: str, *, json: Any = None,
                       timeout: float | None = None) -> Any:
        try:
            resp = await self._client.request(
                method, path, json=json,
                timeout=httpx.Timeout(timeout) if timeout else httpx.USE_CLIENT_DEFAULT)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.RemoteProtocolError) as exc:
            raise OllamaUnavailable(f"Ollama não está acessível em {self.base_url}") from exc
        except httpx.TimeoutException as exc:
            raise OllamaUnavailable(f"O Ollama não respondeu a tempo ({self.base_url})") from exc
        except httpx.TransportError as exc:  # conexão caiu no meio (ReadError, WriteError...)
            raise OllamaUnavailable(f"A conexão com o Ollama foi interrompida ({self.base_url})") from exc
        if resp.status_code >= 400:
            raise OllamaError(_error_message(resp.status_code, resp.content))
        return resp.json() if resp.content else {}

    async def version(self) -> str:
        data = await self._request("GET", "/api/version", timeout=5.0)
        return str(data.get("version", ""))

    async def list_models(self) -> list[ModelInfo]:
        data = await self._request("GET", "/api/tags", timeout=10.0)
        models = []
        for m in data.get("models", []) or []:
            details = m.get("details") or {}
            models.append(ModelInfo(
                name=m.get("name") or m.get("model", ""),
                size=int(m.get("size") or 0),
                modified_at=m.get("modified_at", ""),
                family=details.get("family", "") or "",
                parameter_size=details.get("parameter_size", "") or "",
                quantization=details.get("quantization_level", "") or "",
                digest=m.get("digest", "") or "",
            ))
        models.sort(key=lambda x: x.name.lower())
        return models

    async def running_models(self) -> list[RunningModel]:
        data = await self._request("GET", "/api/ps", timeout=10.0)
        out = []
        for m in data.get("models", []) or []:
            out.append(RunningModel(
                name=m.get("name") or m.get("model", ""),
                size_vram=int(m.get("size_vram") or 0),
                expires_at=m.get("expires_at", "") or "",
                context_length=m.get("context_length"),
            ))
        return out

    async def show(self, model: str) -> dict[str, Any]:
        data = await self._request("POST", "/api/show", json={"model": model}, timeout=20.0)
        info = data.get("model_info") or {}
        ctx = None
        for k, v in info.items():
            if k.endswith(".context_length"):
                ctx = int(v)
                break
        return {
            "model": model,
            "capabilities": data.get("capabilities") or [],
            "context_length": ctx,
            "details": data.get("details") or {},
        }

    async def unload(self, model: str) -> None:
        await self._request("POST", "/api/generate", json={"model": model, "keep_alive": 0}, timeout=30.0)

    async def chat(self, model: str, messages: list[dict[str, Any]], *,
                   format: dict[str, Any] | str | None = None, options: dict[str, Any] | None = None,
                   think: bool | None = None, keep_alive: str | int | None = None,
                   timeout: float | None = None) -> dict[str, Any]:
        """Resposta única (sem streaming). Usada pelo roteador, testes de função e extrações."""
        payload = _chat_payload(model, messages, False, options, keep_alive, None, think, format)
        data = await self._request("POST", "/api/chat", json=payload, timeout=timeout)
        msg = data.get("message") or {}
        return {
            "content": msg.get("content", "") or "",
            "thinking": msg.get("thinking", "") or "",
            "tool_calls": msg.get("tool_calls") or [],
            "prompt_tokens": data.get("prompt_eval_count"),
            "output_tokens": data.get("eval_count"),
        }

    async def embed(self, model: str, inputs: list[str], *, keep_alive: str | int | None = None,
                    timeout: float | None = 120.0) -> list[list[float]]:
        """Vetores de embeddings (/api/embed). O Ollama já devolve vetores normalizados."""
        payload: dict[str, Any] = {"model": model, "input": inputs}
        if keep_alive is not None:
            payload["keep_alive"] = keep_alive
        data = await self._request("POST", "/api/embed", json=payload, timeout=timeout)
        vectors = data.get("embeddings") or []
        if len(vectors) != len(inputs):
            raise OllamaError("O modelo de embeddings devolveu uma resposta incompleta")
        return vectors

    async def chat_stream(self, model: str, messages: list[dict[str, Any]], *,
                          options: dict[str, Any] | None = None,
                          keep_alive: str | int | None = None,
                          tools: list[dict[str, Any]] | None = None,
                          think: bool | None = None) -> AsyncIterator[ChatChunk]:
        """Gera os pedaços da resposta. Cancelar a tarefa que consome o iterador fecha a conexão,
        e o Ollama interrompe a geração."""
        payload = _chat_payload(model, messages, True, options, keep_alive, tools, think, None)
        try:
            async with self._client.stream("POST", "/api/chat", json=payload) as resp:
                if resp.status_code >= 400:
                    body = await resp.aread()
                    raise OllamaError(_error_message(resp.status_code, body))
                async for line in resp.aiter_lines():
                    if not line.strip():
                        continue
                    data = orjson.loads(line)
                    if data.get("error"):
                        raise OllamaError(str(data["error"]))
                    msg = data.get("message") or {}
                    yield ChatChunk(
                        content=msg.get("content", "") or "",
                        thinking=msg.get("thinking", "") or "",
                        done=bool(data.get("done")),
                        done_reason=data.get("done_reason"),
                        prompt_tokens=data.get("prompt_eval_count"),
                        output_tokens=data.get("eval_count"),
                        tool_calls=msg.get("tool_calls") or [],
                        raw=data,
                    )
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise OllamaUnavailable(f"Ollama não está acessível em {self.base_url}") from exc
        except httpx.ReadTimeout as exc:
            raise OllamaError("O modelo demorou demais para responder (tempo limite excedido)") from exc
        except httpx.RemoteProtocolError as exc:
            raise OllamaUnavailable("A conexão com o Ollama caiu durante a resposta") from exc


def _chat_payload(model: str, messages: list[dict[str, Any]], stream: bool, options: dict[str, Any] | None,
                  keep_alive: str | int | None, tools: list[dict[str, Any]] | None, think: bool | None,
                  fmt: dict[str, Any] | str | None) -> dict[str, Any]:
    payload: dict[str, Any] = {"model": model, "messages": messages, "stream": stream}
    if options:
        payload["options"] = options
    if keep_alive is not None:
        payload["keep_alive"] = keep_alive
    if tools:
        payload["tools"] = tools
    if think is not None:
        payload["think"] = think
    if fmt is not None:
        payload["format"] = fmt
    return payload


def _error_message(status: int, body: bytes) -> str:
    try:
        detail = orjson.loads(body).get("error", "")
    except Exception:  # noqa: BLE001
        detail = body[:200].decode("utf-8", "replace")
    if status == 404 and "not found" in str(detail).lower():
        return f"Modelo não encontrado no Ollama: {detail}"
    return f"Ollama respondeu {status}: {detail}" if detail else f"Ollama respondeu {status}"
