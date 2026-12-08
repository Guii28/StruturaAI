"""Comandos RPC da tela de Conteúdo. Eventos: `content.changed`."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from struturaai.core.content.store import CONTENT_TYPES, FORMATS, PLATFORMS, ContentStore
from struturaai.core.memory.store import LockedError, NotFound
from struturaai.shared.ipc import protocol as p

LIST_FILTERS = ("view", "client_id", "project_id", "space_id", "stage_id", "platform", "query", "date_from", "date_to")
UserAction = Callable[[str, dict], Awaitable[dict]]


def _req(params: dict[str, Any], key: str, kind: type = str) -> Any:
    v = params.get(key)
    if not isinstance(v, kind) or (kind is str and not v):
        raise p.RpcError(p.INVALID_PARAMS, f"Parâmetro obrigatório ausente ou inválido: {key}")
    return v


def register(server: Any, store: ContentStore, changed: Callable[[str], None], user_action: UserAction) -> None:
    def guard(fn: Callable[[dict], Any], reason: str = "") -> Callable[[dict], Awaitable[Any]]:
        async def wrapped(params: dict) -> Any:
            try:
                result = fn(params)
            except NotFound as exc:
                raise p.RpcError(p.NOT_FOUND, "Conteúdo ou item não encontrado") from exc
            except LockedError as exc:
                raise p.RpcError(p.APP_ERROR, "Campo corrigido pelo usuário") from exc
            except ValueError as exc:
                raise p.RpcError(p.INVALID_PARAMS, str(exc)) from exc
            if reason:
                changed(reason)
            return result
        return wrapped

    def meta(_: dict) -> dict:
        def nodes(sql: str) -> list[dict]:
            return [{"id": r[0], "title": r[1]} for r in store.conn.execute(sql)]

        return {
            "stages": store.stages(),
            "platforms": list(PLATFORMS), "formats": list(FORMATS), "content_types": list(CONTENT_TYPES),
            "clients": nodes("SELECT n.id, n.title FROM node n LEFT JOIN organization o ON o.node_id=n.id "
                             "WHERE n.deleted_at IS NULL AND (n.type='organization' OR n.id IN "
                             "(SELECT client_org_id FROM content_item)) "
                             "ORDER BY COALESCE(o.is_client, 0) DESC, n.title COLLATE NOCASE"),
            "projects": nodes("SELECT id, title FROM node WHERE type='project' AND deleted_at IS NULL "
                              "ORDER BY title COLLATE NOCASE"),
            "people": nodes("SELECT id, title FROM node WHERE type='person' AND deleted_at IS NULL "
                            "ORDER BY title COLLATE NOCASE"),
        }

    def listing(params: dict) -> dict:
        filters = {k: params[k] for k in LIST_FILTERS if params.get(k)}
        base = {k: v for k, v in filters.items() if k not in ("view", "date_from", "date_to", "stage_id")}
        return {"items": store.list(**filters), "counts": store.counts(**base)}

    def get(params: dict) -> dict:
        return store.detail(_req(params, "id"))

    def create(params: dict) -> dict:
        values = dict(_req(params, "values", dict))
        title = values.pop("title", "")
        stage = values.pop("stage_id", None)
        return store.create(title, stage_id=stage, **values)

    def update(params: dict) -> dict:
        return store.update(_req(params, "id"), _req(params, "values", dict))

    def move(params: dict) -> dict:
        return store.move(_req(params, "id"), _req(params, "stage_id"), note=str(params.get("note") or ""))

    async def delete(params: dict) -> dict:
        return await user_action("excluir_conteudo", {"conteudo": _req(params, "id")})

    def file_add(params: dict) -> dict:
        return store.add_file(_req(params, "id"), _req(params, "path"), label=str(params.get("label") or ""),
                              kind=str(params.get("kind") or ""))

    def file_remove(params: dict) -> dict:
        return {"content_id": store.remove_file(_req(params, "file_id"))}

    def project_files(params: dict) -> list:
        return store.project_files(_req(params, "project_id"))

    def stage_create(params: dict) -> dict:
        return store.create_stage(_req(params, "label"), params.get("color") or None)

    def stage_update(params: dict) -> dict:
        return store.update_stage(_req(params, "id"), _req(params, "values", dict))

    def stage_shift(params: dict) -> dict:
        store.move_stage_order(_req(params, "id"), int(params.get("offset", 0)))
        return {"ok": True}

    def stage_remove(params: dict) -> dict:
        return {"moved": store.archive_stage(_req(params, "id"), _req(params, "move_to"))}

    r = server.register
    r("content.meta", guard(meta))
    r("content.list", guard(listing))
    r("content.get", guard(get))
    r("content.create", guard(create, "created"))
    r("content.update", guard(update, "updated"))
    r("content.move", guard(move, "moved"))
    r("content.delete", delete)
    r("content.file.add", guard(file_add, "updated"))
    r("content.file.remove", guard(file_remove, "updated"))
    r("content.project_files", guard(project_files))
    r("content.stage.create", guard(stage_create, "stages"))
    r("content.stage.update", guard(stage_update, "stages"))
    r("content.stage.shift", guard(stage_shift, "stages"))
    r("content.stage.remove", guard(stage_remove, "stages"))
