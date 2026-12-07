"""Protocolo interno: JSON-RPC 2.0 serializado com orjson.

Mensagens:
- requisição:   {"jsonrpc": "2.0", "id": "...", "method": "...", "params": {...}}
- resposta:     {"jsonrpc": "2.0", "id": "...", "result": ...} ou {"..., "error": {"code", "message", "data"}}
- evento:       {"jsonrpc": "2.0", "method": "event", "params": {"seq": n, "name": "...", "data": {...}}}
"""

from __future__ import annotations

from typing import Any

import orjson

JSONRPC = "2.0"

# Códigos de erro (padrão JSON-RPC + faixa própria -32000..-32099)
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
APP_ERROR = -32000
NOT_FOUND = -32004
OLLAMA_UNAVAILABLE = -32010
OLLAMA_ERROR = -32011


class RpcError(Exception):
    def __init__(self, code: int, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data

    def to_dict(self) -> dict[str, Any]:
        err: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.data is not None:
            err["data"] = self.data
        return err


def encode(obj: dict[str, Any]) -> bytes:
    return orjson.dumps(obj, option=orjson.OPT_NON_STR_KEYS)


def decode(raw: bytes) -> dict[str, Any]:
    obj = orjson.loads(raw)
    if not isinstance(obj, dict) or obj.get("jsonrpc") != JSONRPC:
        raise RpcError(INVALID_REQUEST, "Mensagem inválida")
    return obj


def request(req_id: str, method: str, params: dict[str, Any] | None = None) -> bytes:
    return encode({"jsonrpc": JSONRPC, "id": req_id, "method": method, "params": params or {}})


def result(req_id: str, value: Any) -> bytes:
    return encode({"jsonrpc": JSONRPC, "id": req_id, "result": value})


def error(req_id: str | None, err: RpcError) -> bytes:
    return encode({"jsonrpc": JSONRPC, "id": req_id, "error": err.to_dict()})


def event(seq: int, name: str, data: dict[str, Any]) -> bytes:
    return encode({"jsonrpc": JSONRPC, "method": "event", "params": {"seq": seq, "name": name, "data": data}})
