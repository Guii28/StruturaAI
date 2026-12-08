"""Ferramentas da agenda: criar compromisso, ver a agenda, alterar e excluir."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from pydantic import BaseModel, Field

from struturaai.core.ai.tools.base import ToolContext, ToolError, ToolOutcome, ToolRegistry, ToolSpec
from struturaai.core.ai.tools.task_tools import QUANDO, parse_when, resolve, resolve_people
from struturaai.core.memory.store import LockedError, NotFound
from struturaai.core.tasks import dates
from struturaai.core.tasks.service import ProductivityService


class CriarCompromisso(BaseModel):
    titulo: str = Field(..., min_length=2, max_length=200, description="Nome do compromisso, sem a data")
    quando: str = Field(..., min_length=2, max_length=100, description=QUANDO + " Sem horário = dia inteiro.")
    duracao_minutos: int = Field(60, ge=5, le=20160)
    local: str = Field("", max_length=200)
    pessoas: list[str] = Field(default_factory=list, max_length=15, description="Pessoas ou empresas envolvidas")
    projeto: str = Field("", max_length=120)
    descricao: str = Field("", max_length=2000)
    lembrete_minutos: int = Field(-1, ge=-1, le=40320, description="Avisar tantos minutos antes; -1 = padrão")


class VerAgenda(BaseModel):
    de: str = Field("hoje", max_length=60, description=QUANDO)
    dias: int = Field(1, ge=1, le=62, description="Quantos dias a partir de 'de'")
    todos_os_espacos: bool = Field(False, description="true só se o usuário pedir a agenda inteira")


class AtualizarCompromisso(BaseModel):
    compromisso: str = Field(..., min_length=2, max_length=200, description="ID ou título")
    titulo: str = Field("", max_length=200)
    quando: str = Field("", max_length=100, description="Nova data ou horário. " + QUANDO)
    duracao_minutos: int = Field(0, ge=0, le=20160, description="0 = manter")
    local: str = Field("", max_length=200)
    data_da_ocorrencia: str = Field("", max_length=40,
                                    description="Em compromisso repetitivo, a data (AAAA-MM-DD) para mudar só ela")


class ExcluirCompromisso(BaseModel):
    compromisso: str = Field(..., min_length=2, max_length=200, description="ID ou título")
    data_da_ocorrencia: str = Field("", max_length=40,
                                    description="Em compromisso repetitivo, a data (AAAA-MM-DD) para excluir só ela")


def brief(o: dict) -> dict:
    return {"id": o["id"], "titulo": o["title"], "data": o["start_day"], "inicio": o["start_time"] or "dia inteiro",
            "fim": o["end_time"], "local": o["location"], "pessoas": [p["title"] for p in o["people"]],
            "calendario": o["calendar_name"], "repete": o["rrule_label"]}


def register(registry: ToolRegistry, service: ProductivityService) -> None:
    events = service.events

    def scope(ctx: ToolContext, text: str):
        return service.memory.scope_for(ctx.conversation_id, text)

    def actor(ctx: ToolContext) -> str:
        return "ai" if ctx.requested_by == "ai" else "user"

    def find(ctx: ToolContext, ref: str) -> dict:
        try:
            return events.find(ref, scope=scope(ctx, ref))
        except NotFound as exc:
            raise ToolError(f"Não encontrei o compromisso “{ref}”.") from exc
        except ValueError as exc:
            raise ToolError(str(exc)) from exc

    def occurrence_key(event: dict, text: str) -> str | None:
        """A chave da ocorrência a partir da data local informada (ou a própria chave, vinda da interface)."""
        if not text.strip() or not event["rrule"]:
            return None
        if "T" in text:
            return text
        parsed = dates.parse_day(text)
        if not parsed.found:
            raise ToolError(f"Não entendi a data “{text}”.")
        for o in events.occurrences(parsed.day, parsed.day, include_hidden=True):
            if o["id"] == event["id"]:
                return o["occurrence"]
        raise ToolError(f"“{event['title']}” não acontece em {parsed.day:%d/%m/%Y}.")

    def default_reminder() -> int | None:
        minutes = service.settings.get_all()["calendar.default_reminder_minutes"]
        return minutes if minutes >= 0 else None

    async def criar(ctx: ToolContext, a: CriarCompromisso) -> ToolOutcome:
        day, at, end, rrule = parse_when(a.quando)
        end_day = end_time = None
        if at is not None:
            finish = datetime.combine(day, end) if end else datetime.combine(day, at) + timedelta(
                minutes=a.duracao_minutos)
            end_day, end_time = finish.date(), finish.time()
        project_id = resolve(service, a.projeto, ("project",), "o projeto") if a.projeto.strip() else None
        people, missing = resolve_people(service, a.pessoas)
        current = scope(ctx, a.titulo)
        minutes = a.lembrete_minutos if a.lembrete_minutos >= 0 else default_reminder()
        try:
            item = events.create(a.titulo, day, at, end_day, end_time, description=a.descricao, location=a.local,
                                 project_id=project_id, people=people, rrule=rrule, reminder_minutes=minutes,
                                 space_id=current.space_id if current and not project_id else None,
                                 actor=actor(ctx))
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        service.changed("calendar")
        result = brief(item)
        if missing:
            result["pessoas_nao_encontradas"] = missing
        overlaps = [o["title"] for o in events.occurrences(day, day) if o["id"] != item["id"] and at
                    and not o["all_day"] and o["start_time"] < item["end_time"] and o["end_time"] > item["start_time"]]
        if overlaps:
            result["conflito_de_horario_com"] = overlaps
        return ToolOutcome(result, undo={"id": item["id"]})

    async def desfazer_criar(payload: dict) -> None:
        events.delete(payload["id"])
        service.changed("calendar")

    async def ver(ctx: ToolContext, a: VerAgenda) -> ToolOutcome:
        first: date = parse_when(a.de)[0]
        last = first + timedelta(days=a.dias - 1)
        found = events.occurrences(first, last,
                                   scope=None if a.todos_os_espacos else scope(ctx, a.de))
        return ToolOutcome({"de": first.isoformat(), "ate": last.isoformat(), "total": len(found),
                            "compromissos": [brief(o) for o in found[:60]]})

    async def atualizar(ctx: ToolContext, a: AtualizarCompromisso) -> ToolOutcome:
        event = find(ctx, a.compromisso)
        changes: dict = {}
        if a.titulo.strip():
            changes["title"] = a.titulo
        if a.local.strip():
            changes["location"] = a.local
        key = occurrence_key(event, a.data_da_ocorrencia)
        if a.quando.strip():
            parsed = dates.parse_day(a.quando)
            if not parsed.found:
                raise ToolError(f"Não entendi a data “{a.quando}”.")
            only_time = parsed.at is not None and not any(
                c in a.quando.lower() for c in ("/", "dia", "hoje", "amanh", "feira", "segunda", "terça", "quarta",
                                                "quinta", "sexta", "sábado", "domingo", "semana", "mês"))
            if not only_time and not (event["rrule"] and not key):
                changes["start_day"] = parsed.day
            if parsed.at is not None:
                changes["start_time"] = parsed.at
            if parsed.end is not None:
                changes["end_time"] = parsed.end
        if a.duracao_minutos:
            at = changes.get("start_time") or (event["start_time"] and datetime.strptime(
                event["start_time"], "%H:%M").time())
            if at:
                day = changes.get("start_day") or date.fromisoformat(event["start_day"])
                finish = datetime.combine(day, at) + timedelta(minutes=a.duracao_minutos)
                changes["end_day"], changes["end_time"] = finish.date(), finish.time()
        if not changes:
            raise ToolError("Nada para alterar no compromisso.")
        snapshot = events.snapshot(event["id"])
        try:
            updated = events.update(event["id"], changes, actor=actor(ctx), occurrence=key)
        except LockedError as exc:
            raise ToolError("Esse campo foi corrigido pelo próprio usuário e não pode ser alterado pela IA.") from exc
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        service.changed("calendar")
        created = updated["id"] if updated["id"] != event["id"] else None
        return ToolOutcome(brief(updated), undo={"snapshot": snapshot, "created": created})

    async def desfazer_atualizar(payload: dict) -> None:
        if payload["created"]:
            events.delete(payload["created"])
        events.restore_snapshot(payload["snapshot"])
        service.changed("calendar")

    async def excluir(ctx: ToolContext, a: ExcluirCompromisso) -> ToolOutcome:
        event = find(ctx, a.compromisso)
        try:
            payload = events.delete(event["id"], actor=actor(ctx),
                                    occurrence=occurrence_key(event, a.data_da_ocorrencia))
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        service.changed("calendar")
        return ToolOutcome({"id": event["id"], "titulo": event["title"], "excluido": True}, undo=payload)

    async def desfazer_excluir(payload: dict) -> None:
        events.restore(payload)
        service.changed("calendar")

    def title(ref: str) -> str:
        return service.links.title(ref) or ref

    registry.register(ToolSpec(
        "criar_compromisso", "Marca um compromisso, reunião ou evento na agenda do usuário. Passe a data e o "
        "horário nas palavras do usuário no campo quando.", CriarCompromisso, "criar_compromisso", "write", criar,
        lambda a: f"Marcar “{a.titulo}” para {a.quando}", undo=desfazer_criar))
    registry.register(ToolSpec(
        "ver_agenda", "Consulta os compromissos da agenda do usuário num dia ou período.", VerAgenda,
        "consultar_memoria", "read", ver, lambda a: f"Consultar a agenda ({a.de})"))
    registry.register(ToolSpec(
        "atualizar_compromisso", "Remarca ou altera um compromisso existente.", AtualizarCompromisso,
        "atualizar_calendario", "write", atualizar, lambda a: f"Alterar o compromisso “{title(a.compromisso)}”",
        undo=desfazer_atualizar))
    registry.register(ToolSpec(
        "excluir_compromisso", "Exclui um compromisso (ou uma única data de um compromisso repetitivo).",
        ExcluirCompromisso, "excluir_dados", "write", excluir,
        lambda a: f"Excluir o compromisso “{title(a.compromisso)}”", undo=desfazer_excluir))
