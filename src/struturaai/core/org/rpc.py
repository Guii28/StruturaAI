"""Comandos RPC da organização (telas Setores, Pessoas e empresas, Projetos)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from struturaai.core.memory.store import TYPE_LABELS, LockedError, NotFound
from struturaai.core.org.service import OrgService
from struturaai.core.org.store import (
    CONTACT_KINDS,
    CONTACT_LABELS,
    FIELD_TYPES,
    PRIORITIES,
    PRIORITY_LABELS,
    SPACE_KIND_LABELS,
    SPACE_KINDS,
    SUGGESTED_SECTORS,
    DuplicateError,
)
from struturaai.shared.ipc import protocol as p

UserAction = Callable[[str, dict], Awaitable[dict]]
INTERNAL = {"about", "subject_of", "mentions", "mentioned_in", "derived_from", "source_of",
            "in_space", "space_includes", "space_of", "has_space"}


def _req(params: dict[str, Any], key: str, kind: type = str) -> Any:
    v = params.get(key)
    if not isinstance(v, kind) or (kind is str and not v):
        raise p.RpcError(p.INVALID_PARAMS, f"Parâmetro obrigatório ausente ou inválido: {key}")
    return v


def register(server: Any, org: OrgService, user_action: UserAction) -> None:
    store = org.store
    mem = store.mem
    conn = org.conn

    def guard(fn: Callable[[dict], Any], reason: str | None = None) -> Callable[[dict], Awaitable[Any]]:
        async def wrapped(params: dict) -> Any:
            try:
                out = fn(params or {})
            except NotFound as exc:
                raise p.RpcError(p.NOT_FOUND, "Item não encontrado") from exc
            except LockedError as exc:
                raise p.RpcError(p.APP_ERROR, "Campo corrigido pelo usuário") from exc
            except DuplicateError as exc:
                raise p.RpcError(p.APP_ERROR, f"Já existe “{exc.existing['title']}”") from exc
            except ValueError as exc:
                raise p.RpcError(p.INVALID_PARAMS, str(exc)) from exc
            if reason:
                org.changed(reason)
                org.memory.changed(reason)
            return out
        return wrapped

    # ------------------------------------------------------------------ geral
    def meta(_: dict) -> dict:
        return {"stats": store.stats(),
                "space_kinds": [{"code": k, "label": SPACE_KIND_LABELS[k]} for k in SPACE_KINDS],
                "contact_kinds": [{"code": k, "label": CONTACT_LABELS[k]} for k in CONTACT_KINDS],
                "field_types": list(FIELD_TYPES),
                "priorities": [{"code": k, "label": PRIORITY_LABELS[k]} for k in PRIORITIES],
                "stages": store.stages(), "categories": store.categories(),
                "suggested_sectors": [s for s in SUGGESTED_SECTORS if not store.find_sector(s)]}

    # ------------------------------------------------------------------ setores
    def sector_create(prm: dict) -> dict:
        return store.create_sector(_req(prm, "name"), str(prm.get("description", "")), prm.get("color"),
                                   prm.get("icon"))

    def sectors_create_many(prm: dict) -> list:
        out = []
        for name in prm.get("names", []):
            if isinstance(name, str) and name.strip() and not store.find_sector(name):
                out.append(store.create_sector(name))
        return out

    def sector_delete(prm: dict) -> dict:
        return store.delete_sector(_req(prm, "id"))

    # ------------------------------------------------------------------ espaços
    def space_create(prm: dict) -> dict:
        return store.create_space(_req(prm, "title"), sector_id=prm.get("sector_id") or None,
                                  kind=prm.get("kind") or "other", description=str(prm.get("description", "")),
                                  entity_id=prm.get("entity_id") or None,
                                  parent_space_id=prm.get("parent_space_id") or None,
                                  allow_similar=bool(prm.get("allow_similar", True)))

    def space_get(prm: dict) -> dict:
        sid = _req(prm, "id")
        sp = store.space(sid)
        sp.update(store.space_counts(sid))
        mems = conn.execute(
            "SELECT DISTINCT m.node_id FROM memory_item m JOIN node n ON n.id=m.node_id AND n.deleted_at IS NULL "
            "WHERE m.status IN ('active','suggested') AND (n.space_id=? OR m.subject_id=?) "
            "ORDER BY n.created_at DESC LIMIT 200", (sid, sp["entity_id"] or "")).fetchall()
        convs = [c for c in org.memory.conversations.list(space_id=sid)]
        entity = store.contact_detail_basic(sp["entity_id"]) if sp["entity_type"] in ("person", "organization") \
            else None
        return {"space": sp, "members": store.space_members(sid),
                "projects": [store.project(pid) for pid in store.space_projects(sid)],
                "conversations": convs, "memories": [mem.memory(r[0]) for r in mems],
                "entity": entity, "children": [s for s in store.spaces(include_archived=True)
                                               if s["parent_space_id"] == sid],
                "history": mem.history(sid, 60)}

    def space_update(prm: dict) -> dict:
        return store.update_space(_req(prm, "id"), _req(prm, "values", dict))

    async def node_delete(prm: dict) -> dict:
        out = await user_action("excluir_memoria", {"item_id": _req(prm, "id")})
        org.changed("deleted")
        return out

    def member_add(prm: dict) -> dict:
        return store.add_to_space(_req(prm, "space_id"), _req(prm, "node_id"))

    def member_remove(prm: dict) -> dict:
        store.remove_from_space(_req(prm, "space_id"), _req(prm, "node_id"))
        return {"ok": True}

    def suggestion_accept(prm: dict) -> dict:
        s = store.resolve_space_suggestion(_req(prm, "id"), "accepted")
        node = mem.node(s["entity_id"])
        kind = prm.get("kind") or s["kind"]
        return store.create_space(node["title"], sector_id=prm.get("sector_id") or None, kind=kind,
                                  entity_id=node["id"])

    def suggestion_dismiss(prm: dict) -> dict:
        store.resolve_space_suggestion(_req(prm, "id"), "dismissed")
        return {"ok": True}

    # ------------------------------------------------------------------ pessoas e empresas
    def contacts_list(prm: dict) -> list:
        return store.contacts_list(types=prm.get("types") or None, query=str(prm.get("query", "")),
                                   category=str(prm.get("category", "")), clients_only=bool(prm.get("clients_only")),
                                   space_id=prm.get("space_id") or None)

    def contact_get(prm: dict) -> dict:
        nid = _req(prm, "id")
        d = store.contact_detail_basic(nid)
        if d["type"] not in ("person", "organization"):
            raise ValueError("não é uma pessoa ou empresa")
        rels = [r for r in mem.relations(nid) if r["rel"] not in INTERNAL and r["other_type"] != "conversation"]
        convs = [r for r in mem.relations(nid) if r["other_type"] == "conversation"]
        facts = mem.memories_of(nid)
        return {"entity": d, "aliases": [a for a in mem.aliases(nid) if a != d["title"]],
                "relations": rels, "projects": store.projects_of(nid), "spaces": store.spaces_of(nid),
                "facts": [f for f in facts if f["kind"] not in ("task", "event")],
                "pending": [f for f in facts if f["kind"] in ("task", "event")],
                "conversations": convs, "history": mem.history(nid, 60)}

    def contact_create(prm: dict) -> dict:
        t = _req(prm, "type")
        if mem.find_by_alias(_req(prm, "title"), (t,)) and not prm.get("allow_duplicate"):
            raise DuplicateError(mem.find_by_alias(prm["title"], (t,))[0])
        return store.create_contact_entity(t, prm["title"], summary=str(prm.get("summary", "")),
                                           category=str(prm.get("category", "")),
                                           is_client=bool(prm.get("is_client")), notes=str(prm.get("notes", "")),
                                           contacts=[c for c in prm.get("contacts", []) if isinstance(c, dict)])

    def contact_update(prm: dict) -> dict:
        return store.update_contact_entity(_req(prm, "id"), _req(prm, "values", dict))

    def cp_add(prm: dict) -> dict:
        return store.add_contact_point(_req(prm, "owner_id"), _req(prm, "kind"), _req(prm, "value"),
                                       prm.get("label") or None, primary=prm.get("is_primary"))

    def cp_update(prm: dict) -> dict:
        return store.update_contact_point(_req(prm, "id"), _req(prm, "values", dict))

    def cp_remove(prm: dict) -> dict:
        return store.remove_contact_point(_req(prm, "id"))

    # ------------------------------------------------------------------ campos personalizados
    def fields_list(prm: dict) -> list:
        return store.field_defs(prm.get("applies_to") or None)

    def field_create(prm: dict) -> dict:
        return store.create_field_def(_req(prm, "applies_to"), _req(prm, "label"), prm.get("data_type") or "text",
                                      prm.get("options") or None)

    def field_update(prm: dict) -> dict:
        return store.update_field_def(_req(prm, "id"), _req(prm, "values", dict))

    def field_delete(prm: dict) -> dict:
        store.delete_field_def(_req(prm, "id"))
        return {"ok": True}

    def field_set(prm: dict) -> dict:
        store.set_field_value(_req(prm, "node_id"), _req(prm, "field_id"), prm.get("value"))
        return {"fields": store.field_values(prm["node_id"])}

    # ------------------------------------------------------------------ projetos
    def projects_list(prm: dict) -> list:
        return store.projects(stage_ids=prm.get("stage_ids") or None, client_id=prm.get("client_id") or None,
                              space_id=prm.get("space_id") or None, priority=prm.get("priority") or None,
                              query=str(prm.get("query", "")), include_done=bool(prm.get("include_done", True)),
                              responsible_id=prm.get("responsible_id") or None, sort=prm.get("sort") or "due")

    def project_get(prm: dict) -> dict:
        pid = _req(prm, "id")
        pr = store.project(pid)
        facts = mem.memories_of(pid)
        return {"project": pr, "fields": store.field_values(pid),
                "decisions": [f for f in facts if f["kind"] == "decision"],
                "facts": [f for f in facts if f["kind"] != "decision"],
                "relations": [r for r in mem.relations(pid)
                              if r["rel"] not in INTERNAL and r["other_type"] != "conversation"],
                "conversations": [r for r in mem.relations(pid) if r["other_type"] == "conversation"],
                "history": mem.history(pid, 80)}

    def project_create(prm: dict) -> dict:
        return store.create_project(_req(prm, "title"), description=str(prm.get("description", "")),
                                    client_id=prm.get("client_id") or None, space_id=prm.get("space_id") or None,
                                    stage_id=prm.get("stage_id") or None, priority=prm.get("priority") or "normal",
                                    start_date=prm.get("start_date") or None, due_date=prm.get("due_date") or None,
                                    responsible_ids=prm.get("responsible_ids") or [])

    def project_update(prm: dict) -> dict:
        return store.update_project(_req(prm, "id"), _req(prm, "values", dict))

    def stage_create(prm: dict) -> dict:
        return store.create_stage(_req(prm, "label"), prm.get("color"), is_terminal=bool(prm.get("is_terminal")))

    def stage_update(prm: dict) -> dict:
        return store.update_stage(_req(prm, "id"), _req(prm, "values", dict))

    def stage_reorder(prm: dict) -> dict:
        store.reorder_stages([x for x in prm.get("ids", []) if isinstance(x, str)])
        return {"stages": store.stages()}

    def stage_archive(prm: dict) -> dict:
        return {"moved": store.archive_stage(_req(prm, "id"), _req(prm, "move_to"))}

    def pick(prm: dict) -> list:
        """Opções para escolher (cliente, responsável, membro): nome e tipo."""
        types = [t for t in prm.get("types", ["person", "organization"]) if t in TYPE_LABELS]
        q = str(prm.get("query", ""))
        rows = mem.list_nodes(types, q, int(prm.get("limit", 50)))
        return [{"id": r["id"], "title": r["title"], "type": r["type"],
                 "type_label": TYPE_LABELS.get(r["type"], r["type"])} for r in rows]

    r = server.register
    r("org.meta", guard(meta))
    r("org.sectors.list", guard(lambda prm: store.sectors(bool(prm.get("include_archived")))))
    r("org.sectors.create", guard(sector_create, "sectors"))
    r("org.sectors.create_many", guard(sectors_create_many, "sectors"))
    r("org.sectors.update", guard(lambda prm: store.update_sector(_req(prm, "id"), _req(prm, "values", dict)),
                                  "sectors"))
    r("org.sectors.delete", guard(sector_delete, "sectors"))
    r("org.sectors.reorder", guard(lambda prm: store.reorder_sectors(prm.get("ids", [])) or {"ok": True}, "sectors"))
    r("org.spaces.list", guard(lambda prm: store.spaces(prm.get("sector_id"), bool(prm.get("include_archived")),
                                                        str(prm.get("query", "")))))
    r("org.spaces.get", guard(space_get))
    r("org.spaces.create", guard(space_create, "spaces"))
    r("org.spaces.update", guard(space_update, "spaces"))
    r("org.node.delete", node_delete)
    r("org.spaces.member.add", guard(member_add, "spaces"))
    r("org.spaces.member.remove", guard(member_remove, "spaces"))
    r("org.suggestions.list", guard(lambda _: store.space_suggestions()))
    r("org.suggestions.accept", guard(suggestion_accept, "spaces"))
    r("org.suggestions.dismiss", guard(suggestion_dismiss, "suggestions"))
    r("org.contacts.list", guard(contacts_list))
    r("org.contacts.get", guard(contact_get))
    r("org.contacts.create", guard(contact_create, "contacts"))
    r("org.contacts.update", guard(contact_update, "contacts"))
    r("org.contact_point.add", guard(cp_add, "contacts"))
    r("org.contact_point.update", guard(cp_update, "contacts"))
    r("org.contact_point.remove", guard(cp_remove, "contacts"))
    r("org.fields.list", guard(fields_list))
    r("org.fields.create", guard(field_create, "fields"))
    r("org.fields.update", guard(field_update, "fields"))
    r("org.fields.delete", guard(field_delete, "fields"))
    r("org.fields.set", guard(field_set, "contacts"))
    r("org.projects.list", guard(projects_list))
    r("org.projects.get", guard(project_get))
    r("org.projects.create", guard(project_create, "projects"))
    r("org.projects.update", guard(project_update, "projects"))
    r("org.stages.list", guard(lambda _: store.stages()))
    r("org.stages.create", guard(stage_create, "stages"))
    r("org.stages.update", guard(stage_update, "stages"))
    r("org.stages.reorder", guard(stage_reorder, "stages"))
    r("org.stages.archive", guard(stage_archive, "stages"))
    r("org.pick", guard(pick))
