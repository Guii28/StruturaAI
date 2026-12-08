"""Comandos RPC das telas de Tarefas e Calendário (`tasks.*` e `calendar.*`)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import date, time
from typing import Any

from struturaai.core.calendar.google import GoogleError
from struturaai.core.memory.store import LockedError, NotFound
from struturaai.core.tasks.service import ProductivityService
from struturaai.shared.ipc import protocol as p

UserAction = Callable[[str, dict], Awaitable[dict]]


def _req(params: dict[str, Any], key: str, kind: type = str) -> Any:
    v = params.get(key)
    if not isinstance(v, kind) or (kind is str and not v):
        raise p.RpcError(p.INVALID_PARAMS, f"Parâmetro obrigatório ausente ou inválido: {key}")
    return v


def _values(raw: dict[str, Any]) -> dict[str, Any]:
    """Converte textos de data e hora ('' = limpar) nos tipos usados pelos repositórios."""
    out = dict(raw)
    for key in ("due_day", "start_day", "end_day"):
        if key in out:
            out[key] = date.fromisoformat(out[key]) if out[key] else None
    for key in ("due_time", "start_time", "end_time"):
        if key in out:
            out[key] = time.fromisoformat(out[key]) if out[key] else None
    if "reminder_minutes" in out and out["reminder_minutes"] is not None:
        out["reminder_minutes"] = int(out["reminder_minutes"])
        if out["reminder_minutes"] < 0:
            out["reminder_minutes"] = None
    for key in ("project_id", "parent_id", "rrule"):
        if key in out and not out[key]:
            out[key] = None
    return out


def register(server: Any, service: ProductivityService, user_action: UserAction) -> None:
    tasks, events = service.tasks, service.events
    r = server.register

    def guard(fn: Callable[[dict], Any]) -> Callable[[dict], Awaitable[Any]]:
        async def wrapped(params: dict) -> Any:
            try:
                value = fn(params)
                return await value if hasattr(value, "__await__") else value
            except NotFound as exc:
                raise p.RpcError(p.NOT_FOUND, "Item não encontrado") from exc
            except LockedError as exc:
                raise p.RpcError(p.APP_ERROR, "Campo corrigido pelo usuário") from exc
            except GoogleError as exc:
                raise p.RpcError(p.APP_ERROR, str(exc)) from exc
            except (ValueError, TypeError, KeyError) as exc:
                raise p.RpcError(p.INVALID_PARAMS, str(exc)) from exc
        return wrapped

    # ------------------------------------------------------------------ tarefas
    def task_list(params: dict) -> dict:
        view = params.get("view") or "open"
        items = tasks.list(view, project_id=params.get("project_id") or None,
                           client_id=params.get("client_id") or None, priority=params.get("priority") or None,
                           query=str(params.get("query", "")))
        by = params.get("group") or "date"
        if view == "done":
            groups = [{"key": "done", "title": "Concluídas", "items": items}] if items else []
        else:
            groups = tasks.group(items, by)
        return {"groups": groups, "counts": tasks.counts()}

    def task_get(params: dict) -> dict:
        tid = _req(params, "id")
        return {"task": tasks.get(tid), "subtasks": tasks.subtasks(tid)}

    def task_create(params: dict) -> dict:
        values = _values(_req(params, "values", dict))
        if params.get("natural"):      # campo de criação rápida: a data vem dentro do texto
            parsed = service.quick_parse(values.get("title", ""))
            values["title"] = parsed["title"] or values.get("title", "")
            if parsed["day"]:
                values["due_day"] = date.fromisoformat(parsed["day"])
                values["due_time"] = time.fromisoformat(parsed["time"]) if parsed["time"] else None
                if parsed["time"] and service.settings.get_all()["tasks.remind_timed"]:
                    values.setdefault("reminder_minutes", 0)
            if parsed["rrule"]:
                values["rrule"] = parsed["rrule"]
        title = str(values.pop("title", "")).strip()
        if not title:
            raise ValueError("escreva o que precisa ser feito")
        task = tasks.create(title, **values)
        service.changed("tasks")
        return task

    def task_update(params: dict) -> dict:
        task = tasks.update(_req(params, "id"), _values(_req(params, "values", dict)))
        service.changed("tasks")
        return task

    async def task_delete(params: dict) -> dict:
        return await user_action("excluir_tarefa", {"tarefa": _req(params, "id")})

    # ------------------------------------------------------------------ calendário
    def agenda(params: dict) -> dict:
        first, last = date.fromisoformat(_req(params, "first")), date.fromisoformat(_req(params, "last"))
        if last < first or (last - first).days > 400:
            raise ValueError("período inválido")
        return service.agenda(first, last, include_tasks=bool(params.get("tasks", True)))

    def event_get(params: dict) -> dict:
        return events.get(_req(params, "id"))

    def event_create(params: dict) -> dict:
        values = _values(_req(params, "values", dict))
        title = str(values.pop("title", "")).strip()
        if not title or not values.get("start_day"):
            raise ValueError("informe o título e a data")
        values["calendar_id"] = values.get("calendar_id") or "cal_local"
        item = events.create(title, values.pop("start_day"), values.pop("start_time", None),
                             values.pop("end_day", None), values.pop("end_time", None), **values)
        service.changed("calendar")
        return item

    def event_update(params: dict) -> dict:
        item = events.update(_req(params, "id"), _values(_req(params, "values", dict)),
                             occurrence=params.get("occurrence") or None)
        service.changed("calendar")
        return item

    async def event_delete(params: dict) -> dict:
        return await user_action("excluir_compromisso", {"compromisso": _req(params, "id"),
                                                         "data_da_ocorrencia": params.get("occurrence") or ""})

    def calendars(_: dict) -> list:
        return events.calendars()

    def calendar_update(params: dict) -> dict:
        item = events.update_calendar(_req(params, "id"), visible=params.get("visible"),
                                      sync_enabled=params.get("sync_enabled"))
        service.changed("calendar")
        return item

    def snooze(params: dict) -> dict:
        return {"ok": service.reminders.snooze(_req(params, "id"), int(params.get("minutes", 10)))}

    # ------------------------------------------------------------------ Google
    def google_status(_: dict) -> dict:
        return service.google_status()

    def google_secret(params: dict) -> dict:
        service.set_secret(str(params.get("secret", "")))
        return service.google_status()

    async def google_connect(_: dict) -> dict:
        return {"url": service.connect()}

    async def google_disconnect(_: dict) -> dict:
        await service.disconnect()
        return service.google_status()

    async def google_sync(_: dict) -> dict:
        await service.sync.refresh_calendars(service.client())
        totals = await service.sync_now()
        service.changed("calendar")
        return totals

    def resolve(params: dict) -> dict:
        service.sync.resolve(_req(params, "id"), _req(params, "choice"))
        service.changed("calendar")
        return service.google_status()

    r("tasks.list", guard(task_list))
    r("tasks.get", guard(task_get))
    r("tasks.create", guard(task_create))
    r("tasks.update", guard(task_update))
    r("tasks.delete", task_delete)
    r("tasks.parse", guard(lambda params: service.quick_parse(str(params.get("text", "")))))
    r("tasks.options", guard(lambda _: service.options()))
    r("calendar.agenda", guard(agenda))
    r("calendar.event.get", guard(event_get))
    r("calendar.event.create", guard(event_create))
    r("calendar.event.update", guard(event_update))
    r("calendar.event.delete", event_delete)
    r("calendar.calendars", guard(calendars))
    r("calendar.calendar.update", guard(calendar_update))
    r("calendar.reminder.snooze", guard(snooze))
    r("calendar.google.status", guard(google_status))
    r("calendar.google.secret", guard(google_secret))
    r("calendar.google.connect", guard(google_connect))
    r("calendar.google.disconnect", guard(google_disconnect))
    r("calendar.google.sync", guard(google_sync))
    r("calendar.google.resolve", guard(resolve))
