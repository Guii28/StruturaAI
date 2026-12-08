"""Comandos RPC dos documentos (tela Documentos)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from struturaai.core.documents.search import query_terms
from struturaai.core.documents.service import DocumentService
from struturaai.core.memory.store import NotFound
from struturaai.shared.ipc import protocol as p

UserAction = Callable[[str, dict], Awaitable[dict]]


def _req(params: dict[str, Any], key: str) -> str:
    v = params.get(key)
    if not isinstance(v, str) or not v:
        raise p.RpcError(p.INVALID_PARAMS, f"Parâmetro obrigatório ausente ou inválido: {key}")
    return v


def register(server: Any, documents: DocumentService, user_action: UserAction) -> None:
    def guard(fn: Callable[[dict], Any]) -> Callable[[dict], Awaitable[Any]]:
        async def wrapped(params: dict) -> Any:
            try:
                out = fn(params)
                return await out if hasattr(out, "__await__") else out
            except NotFound as exc:
                raise p.RpcError(p.NOT_FOUND, "Item não encontrado") from exc
            except ValueError as exc:
                raise p.RpcError(p.INVALID_PARAMS, str(exc)) from exc
        return wrapped

    def status(_: dict) -> dict:
        return {"stats": documents.stats(), "roots": documents.roots(), "projects": documents.projects()}

    def list_documents(params: dict) -> list:
        return documents.list(root_id=params.get("root_id") or None, project_id=params.get("project_id") or None,
                              query=str(params.get("query", "")), status=params.get("status") or None)

    async def search(params: dict) -> list:
        query = _req(params, "query")
        hits = await documents.search.search(
            query, limit=int(params.get("limit", 20)), root_id=params.get("root_id") or None,
            project_id=params.get("project_id") or None, space_id=params.get("space_id") or None,
            semantic_min=documents.settings.get_all()["memory.semantic_threshold"])
        return [h.to_dict(query_terms(query)) for h in hits]

    async def add_root(params: dict) -> dict:
        return await user_action("autorizar_pasta", {
            "caminho": _req(params, "path"), "subpastas": bool(params.get("recursive", True)),
            "projeto_id": params.get("project_id") or "", "espaco_id": params.get("space_id") or ""})

    async def remove_root(params: dict) -> dict:
        return await user_action("remover_pasta", {"pasta_id": _req(params, "id")})

    def root_project(params: dict) -> dict:
        root = documents.set_root_project(_req(params, "id"), params.get("project_id") or None)
        return root

    def rescan(params: dict) -> dict:
        return {"queued": documents.rescan(params.get("id") or None)}

    def reindex(params: dict) -> dict:
        documents.reindex(_req(params, "id"))
        return {"ok": True}

    def link(params: dict) -> dict:
        documents.link(_req(params, "id"), _req(params, "node_id"))
        documents.changed("linked", document_id=params["id"])
        return documents.get(params["id"])

    def unlink(params: dict) -> dict:
        documents.unlink(_req(params, "id"), _req(params, "node_id"))
        documents.changed("linked", document_id=params["id"])
        return documents.get(params["id"])

    r = server.register
    r("documents.status", guard(status))
    r("documents.list", guard(list_documents))
    r("documents.get", guard(lambda q: documents.get(_req(q, "id"))))
    r("documents.search", guard(search))
    r("documents.compare", guard(lambda q: documents.compare(_req(q, "a"), _req(q, "b"))))
    r("documents.roots.add", add_root)
    r("documents.roots.remove", remove_root)
    r("documents.roots.project", guard(root_project))
    r("documents.rescan", guard(rescan))
    r("documents.reindex", guard(reindex))
    r("documents.link", guard(link))
    r("documents.unlink", guard(unlink))
