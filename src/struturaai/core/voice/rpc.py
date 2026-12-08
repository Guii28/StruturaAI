"""Comandos RPC da voz: voice.status, voice.transcribe e voice.cancel."""

from __future__ import annotations

from typing import Any

from struturaai.core.voice.service import VoiceError, VoiceService
from struturaai.shared.ipc import protocol as p


def _req(params: dict[str, Any], key: str) -> str:
    v = params.get(key)
    if not isinstance(v, str) or not v:
        raise p.RpcError(p.INVALID_PARAMS, f"Parâmetro obrigatório ausente ou inválido: {key}")
    return v


def register(server: Any, voice: VoiceService) -> None:
    async def status(_: dict) -> dict:
        return voice.status()

    async def transcribe(params: dict) -> dict:
        try:
            voice.transcribe(_req(params, "request_id"), _req(params, "path"))
        except VoiceError as exc:
            raise p.RpcError(p.APP_ERROR, str(exc)) from exc
        return {"ok": True}

    async def cancel(params: dict) -> dict:
        return {"ok": await voice.cancel(_req(params, "request_id"))}

    server.register("voice.status", status)
    server.register("voice.transcribe", transcribe)
    server.register("voice.cancel", cancel)
