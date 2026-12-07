"""Comandos RPC da memória (tela de Memória da interface)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from struturaai.core.db.connection import transaction
from struturaai.core.memory.service import MemoryService
from struturaai.core.memory.store import ENTITY_TYPES, KIND_LABELS, MEMORY_KINDS, TYPE_LABELS, LockedError, NotFound
from struturaai.shared.ipc import protocol as p

# relações usadas internamente (origem, menções): não aparecem para escolha manual
INTERNAL_RELATIONS = {"about", "subject_of", "mentions", "mentioned_in", "derived_from", "source_of"}
UserAction = Callable[[str, dict], Awaitable[dict]]


def _req(params: dict[str, Any], key: str, kind: type = str) -> Any:
    v = params.get(key)
    if not isinstance(v, kind) or (kind is str and not v):
        raise p.RpcError(p.INVALID_PARAMS, f"Parâmetro obrigatório ausente ou inválido: {key}")
    return v


def register(server: Any, memory: MemoryService, user_action: UserAction) -> None:
    store = memory.store
    r = server.register

    def guard(fn: Callable[[dict], Any]) -> Callable[[dict], Awaitable[Any]]:
        async def wrapped(params: dict) -> Any:
            try:
                return fn(params)
            except NotFound as exc:
                raise p.RpcError(p.NOT_FOUND, "Item não encontrado na memória") from exc
            except LockedError as exc:
                raise p.RpcError(p.APP_ERROR, "Campo corrigido pelo usuário") from exc
            except ValueError as exc:
                raise p.RpcError(p.INVALID_PARAMS, str(exc)) from exc
        return wrapped

    def changed(reason: str) -> None:
        memory.changed(reason)
        memory.jobs.wake()

    # ------------------------------------------------------------------ leitura
    async def stats(_: dict) -> dict:
        return {"counts": store.stats(), "index": memory.vectors.status(), "jobs": memory.jobs.stats(),
                "types": [{"code": t, "label": TYPE_LABELS[t]} for t in ENTITY_TYPES],
                "kinds": [{"code": k, "label": KIND_LABELS[k]} for k in MEMORY_KINDS],
                "relations": [r for r in store.rel_types() if r["code"] not in INTERNAL_RELATIONS]}

    def graph(params: dict) -> dict:
        return store.graph(params.get("center") or None, int(params.get("depth", 1)),
                           params.get("types") or None, int(params.get("limit", 250)),
                           bool(params.get("include_memories", False)))

    def list_nodes(params: dict) -> list:
        return store.list_nodes(params.get("types") or list(ENTITY_TYPES), str(params.get("query", "")),
                                int(params.get("limit", 200)))

    async def search(params: dict) -> list:
        cfg = memory.settings.get_all()
        hits = await memory.search.search(_req(params, "query"), limit=int(params.get("limit", 20)),
                                          types=params.get("types") or None,
                                          semantic_min=cfg["memory.semantic_threshold"])
        return [h.to_dict() for h in hits]

    def node_get(params: dict) -> dict:
        nid = _req(params, "id")
        node = store.node(nid)
        out: dict[str, Any] = {"node": node, "history": store.history(nid, 50),
                               "provenance": memory.provenance(nid)}
        if node["type"] == "memory":
            out["memory"] = store.memory(nid)
        else:
            out["aliases"] = [a for a in store.aliases(nid) if a != node["title"]]
            out["facts"] = store.memories_of(nid, include_inactive=bool(params.get("include_inactive")))
            out["relations"] = [x for x in store.relations(nid) if x["other_type"] != "conversation"]
            out["conversations"] = [x for x in store.relations(nid) if x["other_type"] == "conversation"]
        return out

    def node_create(params: dict) -> dict:
        t = _req(params, "type")
        if t not in ENTITY_TYPES:
            raise ValueError("tipo inválido")
        node = store.create_entity(t, _req(params, "title"), params.get("summary") or None, actor="user",
                                   aliases=[a for a in params.get("aliases", []) if isinstance(a, str)])
        changed("created")
        return node

    def node_update(params: dict) -> dict:
        node = store.update_node(_req(params, "id"), _req(params, "values", dict), actor="user")
        changed("updated")
        return node

    async def node_delete(params: dict) -> dict:
        return await user_action("excluir_memoria", {"item_id": _req(params, "id")})

    def alias_add(params: dict) -> dict:
        store.add_alias(_req(params, "id"), _req(params, "alias"), actor="user")
        changed("updated")
        return {"ok": True}

    def alias_remove(params: dict) -> dict:
        store.remove_alias(_req(params, "id"), _req(params, "alias"), actor="user")
        changed("updated")
        return {"ok": True}

    def fact_create(params: dict) -> dict:
        subject = params.get("subject_id") or None
        if subject:
            store.node(subject)
        item = store.create_memory(params.get("kind") or "fact", _req(params, "text"), subject_id=subject,
                                   actor="user", attribute=params.get("attribute") or None, confidence=1.0)
        changed("created")
        return item

    def fact_update(params: dict) -> dict:
        item = store.update_memory(_req(params, "id"), _req(params, "values", dict), actor="user")
        changed("updated")
        return item

    def fact_review(params: dict) -> dict:
        item = store.review(_req(params, "id"), bool(params.get("accept")))
        changed("reviewed")
        return item

    def pending_review(_: dict) -> list:
        return store.memories(status="suggested", limit=100)

    def edge_create(params: dict) -> dict:
        e = store.add_edge(_req(params, "src"), _req(params, "dst"), _req(params, "rel"), actor="user")
        changed("updated")
        return e

    def edge_delete(params: dict) -> dict:
        store.delete_edge(_req(params, "id"), actor="user")
        changed("updated")
        return {"ok": True}

    async def merge(params: dict) -> dict:
        return await user_action("mesclar_cadastros", {"manter_id": _req(params, "keep"),
                                                      "mesclar_id": _req(params, "merge")})

    def suggestions(_: dict) -> list:
        return store.suggestions()

    def dismiss(params: dict) -> dict:
        store.resolve_suggestion(_req(params, "id"), "dismissed")
        changed("suggestions")
        return {"ok": True}

    def sources(params: dict) -> list:
        return memory.sources_of(_req(params, "message_id"))

    def reindex(_: dict) -> dict:
        n = store.reindex_all()
        model = memory.vectors.model()
        if model:   # vetores são derivados: apagar e gerar de novo em segundo plano
            with transaction(store.conn):
                store.conn.execute("DELETE FROM embedding WHERE model=?", (model,))
        memory.jobs.wake()
        return {"nodes": n, "index": memory.vectors.status()}

    r("memory.stats", stats)
    r("memory.graph", guard(graph))
    r("memory.list", guard(list_nodes))
    r("memory.search", search)
    r("memory.node.get", guard(node_get))
    r("memory.node.create", guard(node_create))
    r("memory.node.update", guard(node_update))
    r("memory.node.delete", node_delete)
    r("memory.alias.add", guard(alias_add))
    r("memory.alias.remove", guard(alias_remove))
    r("memory.fact.create", guard(fact_create))
    r("memory.fact.update", guard(fact_update))
    r("memory.fact.review", guard(fact_review))
    r("memory.review.list", guard(pending_review))
    r("memory.edge.create", guard(edge_create))
    r("memory.edge.delete", guard(edge_delete))
    r("memory.merge", merge)
    r("memory.suggestions", guard(suggestions))
    r("memory.suggestion.dismiss", guard(dismiss))
    r("memory.sources", guard(sources))
    r("memory.reindex", guard(reindex))
