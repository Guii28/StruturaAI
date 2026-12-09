"""Servidor HTTP que imita a API do Ollama, para testes determinísticos (sem GPU nem modelos).

Não é usado pelo aplicativo: existe apenas para os testes automatizados.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading
import time
import unicodedata
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


class FakeOllama:
    def __init__(self) -> None:
        self.models: list[str] = ["llama3.2:3b", "qwen3:4b"]
        self.loaded: set[str] = set()
        self.reply_words: list[str] = ["Olá", ",", " eu", " sou", " o", " modelo", " de", " teste", "."]
        self.word_delay = 0.01
        self.requests: list[dict[str, Any]] = []
        self.fail_chat_with: str | None = None
        self.fail_models: set[str] = set()          # modelos que falham ao carregar (testa a reserva)
        self.tool_models: set[str] = set()          # modelos com capacidade de ferramentas
        self.ctx_max: dict[str, int] = {}           # contexto máximo por modelo (padrão 131072)
        self.enforce_ctx = True                     # recusa, como o Ollama, prompt maior que o num_ctx
        self.chars_per_token = 3.3                  # o JSON das ferramentas rende ~3,3 caracteres por token
        self.tool_calls_queue: list[dict[str, Any]] = []  # chamadas de ferramenta a devolver, em ordem
        self.tools_only_after: str | None = None    # só chama a ferramenta se a última mensagem tiver isto
        self.route_function = "assistant"           # resposta do roteador (saída estruturada)
        self.route_confidence = 0.9
        self.route_map: dict[str, str] = {}          # trecho da mensagem -> função
        self.extractions: dict[str, dict[str, Any]] = {}  # trecho da mensagem -> resultado da extração
        self.embed_dim = 64
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.port = 0

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self, port: int = 0) -> FakeOllama:
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a: Any) -> None:  # silencioso
                pass

            def end_headers(self) -> None:
                # Sem keep-alive: ao parar o servidor, nenhuma conexão antiga continua respondendo.
                self.send_header("Connection", "close")
                self.close_connection = True
                super().end_headers()

            def handle(self) -> None:
                try:
                    super().handle()
                except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                    pass

            def _json(self, code: int, obj: Any) -> None:
                body = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:  # noqa: N802
                if self.path == "/api/version":
                    self._json(200, {"version": "0.40.19-fake"})
                elif self.path == "/api/tags":
                    self._json(200, {"models": [
                        {"name": m, "model": m, "size": 2_000_000_000, "modified_at": "2026-12-01T00:00:00Z",
                         "digest": "sha256:" + str(abs(hash((m, m in fake.tool_models)))),
                         "details": {"family": m.split(":")[0], "parameter_size": "3B",
                                     "quantization_level": "Q4_K_M"}} for m in fake.models]})
                elif self.path == "/api/ps":
                    self._json(200, {"models": [{"name": m, "model": m, "size_vram": 1_000_000_000,
                                                 "expires_at": "2026-12-07T20:00:00Z", "context_length": 8192}
                                                for m in sorted(fake.loaded)]})
                else:
                    self._json(404, {"error": "not found"})

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length) or b"{}")
                fake.requests.append({"path": self.path, "body": payload})
                model = payload.get("model", "")
                if self.path == "/api/show":
                    if model not in fake.models:
                        return self._json(404, {"error": f"model '{model}' not found"})
                    caps = ["embedding"] if "embed" in model else ["completion"]
                    if model in fake.tool_models:
                        caps.append("tools")
                    return self._json(200, {"capabilities": caps,
                                            "model_info": {"llama.context_length":
                                                           fake.ctx_max.get(model, 131072)},
                                            "details": {"family": "llama"}})
                if self.path == "/api/generate":
                    fake.loaded.discard(model)
                    return self._json(200, {"model": model, "done": True, "done_reason": "unload"})
                if self.path == "/api/embed":
                    if model not in fake.models:
                        return self._json(404, {"error": f"model '{model}' not found"})
                    inputs = payload.get("input")
                    inputs = [inputs] if isinstance(inputs, str) else list(inputs or [])
                    return self._json(200, {"model": model, "embeddings": [fake.vector(t) for t in inputs]})
                if self.path == "/api/chat":
                    if model not in fake.models:
                        return self._json(404, {"error": f"model '{model}' not found, try pulling it first"})
                    if model in fake.fail_models:
                        return self._json(500, {"error": "model requires more system memory than is available"})
                    if fake.enforce_ctx and fake.prompt_tokens(payload) > fake.num_ctx(payload):
                        return self._json(400, {"error": "the prompt is longer than the context length "
                                                         "currently available to the model"})
                    fake.loaded.add(model)
                    if payload.get("stream") is False:
                        return self._json(200, fake._single_reply(payload))
                    last = (payload.get("messages") or [{}])[-1].get("content") or ""
                    allowed = fake.tools_only_after is None or fake.tools_only_after in last
                    if payload.get("tools") and fake.tool_calls_queue and allowed:
                        call = fake.tool_calls_queue.pop(0)
                        self.send_response(200)
                        self.send_header("Content-Type", "application/x-ndjson")
                        self.send_header("Transfer-Encoding", "chunked")
                        self.end_headers()
                        self._chunk({"model": model, "message": {"role": "assistant", "content": "",
                                     "tool_calls": [{"function": call}]}, "done": False})
                        self._chunk({"model": model, "message": {"role": "assistant", "content": ""},
                                     "done": True, "done_reason": "stop", "prompt_eval_count": 10,
                                     "eval_count": 5})
                        self.wfile.write(b"0\r\n\r\n")
                        return None
                    self.send_response(200)
                    self.send_header("Content-Type", "application/x-ndjson")
                    self.send_header("Transfer-Encoding", "chunked")
                    self.end_headers()
                    try:
                        for w in fake.reply_words:
                            self._chunk({"model": model, "message": {"role": "assistant", "content": w},
                                         "done": False})
                            time.sleep(fake.word_delay)
                        if fake.fail_chat_with:
                            self._chunk({"error": fake.fail_chat_with})
                        else:
                            self._chunk({"model": model, "message": {"role": "assistant", "content": ""},
                                         "done": True, "done_reason": "stop", "prompt_eval_count": 42,
                                         "eval_count": len(fake.reply_words)})
                        self.wfile.write(b"0\r\n\r\n")
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                        pass
                    return None
                return self._json(404, {"error": "not found"})

            def _chunk(self, obj: Any) -> None:
                data = (json.dumps(obj) + "\n").encode()
                self.wfile.write(f"{len(data):x}\r\n".encode() + data + b"\r\n")
                self.wfile.flush()

        self._server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self._server.daemon_threads = True
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def prompt_tokens(self, payload: dict[str, Any]) -> int:
        text = json.dumps(payload.get("messages") or [], ensure_ascii=False)
        text += json.dumps(payload.get("tools") or [], ensure_ascii=False)
        return int(len(text) / self.chars_per_token)

    def num_ctx(self, payload: dict[str, Any]) -> int:
        asked = (payload.get("options") or {}).get("num_ctx") or 4096
        return min(asked, self.ctx_max.get(payload.get("model", ""), 131072))

    def vector(self, text: str) -> list[float]:
        """Embedding determinístico: saco de palavras (sem acento) espalhado por hash e normalizado.
        Textos com palavras em comum ficam próximos, como num modelo real."""
        t = unicodedata.normalize("NFKD", text.lower())
        t = "".join(c for c in t if not unicodedata.combining(c))
        t = t.removeprefix("search_query: ").removeprefix("search_document: ")
        v = [0.0] * self.embed_dim
        for w in re.findall(r"\w{3,}", t):
            h = int(hashlib.md5(w[:6].encode()).hexdigest(), 16)
            v[h % self.embed_dim] += 1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    def _single_reply(self, payload: dict[str, Any]) -> dict[str, Any]:
        fmt = payload.get("format")
        if isinstance(fmt, dict) and "entidades" in (fmt.get("properties") or {}):
            text = payload["messages"][-1]["content"]
            data = next((v for k, v in self.extractions.items() if k in text),
                        {"relevante": False, "entidades": [], "fatos": [], "relacoes": []})
            return {"model": payload.get("model"), "message": {"role": "assistant", "content": json.dumps(data)},
                    "done": True, "done_reason": "stop", "prompt_eval_count": 50, "eval_count": 30}
        if fmt:
            text = payload["messages"][-1]["content"]
            func = next((f for k, f in self.route_map.items() if k in text), self.route_function)
            content = json.dumps({"funcao": func, "intencao": "teste", "confianca": self.route_confidence})
        else:
            content = "".join(self.reply_words)
        return {"model": payload.get("model"), "message": {"role": "assistant", "content": content},
                "done": True, "done_reason": "stop", "prompt_eval_count": 20, "eval_count": 5}

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None


if __name__ == "__main__":  # servidor manual para testar a interface sem Ollama
    import sys

    f = FakeOllama()
    f.word_delay = 0.05
    f.start(int(sys.argv[1]) if len(sys.argv) > 1 else 11999)
    print("fake ollama em", f.url)
    threading.Event().wait()
