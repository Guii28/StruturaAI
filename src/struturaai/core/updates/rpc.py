"""Comandos RPC das atualizações: update.status, update.check, update.download, update.install, update.install_file."""

from __future__ import annotations

from typing import Any

from struturaai.core.updates.manifest import UpdateError
from struturaai.core.updates.service import UpdateService
from struturaai.shared.ipc import protocol as p


def _req(params: dict[str, Any], key: str) -> str:
    v = params.get(key)
    if not isinstance(v, str) or not v:
        raise p.RpcError(p.INVALID_PARAMS, f"Parâmetro obrigatório ausente ou inválido: {key}")
    return v


def register(server: Any, updates: UpdateService) -> None:
    async def status(_: dict) -> dict:
        return updates.status()

    async def check(_: dict) -> dict:
        try:
            return await updates.check()
        except UpdateError as exc:
            raise p.RpcError(p.APP_ERROR, str(exc)) from exc

    async def download(_: dict) -> dict:
        try:
            return await updates.download()
        except UpdateError as exc:
            raise p.RpcError(p.APP_ERROR, str(exc)) from exc

    async def install(_: dict) -> dict:
        try:
            return await updates.install()
        except UpdateError as exc:
            raise p.RpcError(p.APP_ERROR, str(exc)) from exc

    async def install_file(params: dict) -> dict:
        try:
            return await updates.install_from_file(_req(params, "installer"), _req(params, "manifest"))
        except UpdateError as exc:
            raise p.RpcError(p.APP_ERROR, str(exc)) from exc

    server.register("update.status", status)
    server.register("update.check", check)
    server.register("update.download", download)
    server.register("update.install", install)
    server.register("update.install_file", install_file)
