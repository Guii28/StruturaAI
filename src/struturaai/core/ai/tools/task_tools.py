"""Ferramentas de tarefas: criar, listar, alterar e excluir. Datas são sempre resolvidas por código."""

from __future__ import annotations

from datetime import date, time
from typing import Literal

from pydantic import BaseModel, Field

from struturaai.core.ai.tools.base import ToolContext, ToolError, ToolOutcome, ToolRegistry, ToolSpec
from struturaai.core.memory.store import LockedError, NotFound
from struturaai.core.tasks import dates
from struturaai.core.tasks.service import ProductivityService

Prioridade = Literal["baixa", "normal", "alta", "urgente"]
PRIORITY = {"baixa": "low", "normal": "normal", "alta": "high", "urgente": "urgent"}
STATUS = {"a_fazer": "pending", "em_andamento": "in_progress", "aguardando": "waiting", "concluida": "done",
          "cancelada": "cancelled"}
VIEWS = {"hoje": "today", "amanha": "tomorrow", "semana": "week", "atrasadas": "overdue", "sem_prazo": "no_date",
         "abertas": "open", "concluidas": "done"}
QUANDO = ("Data nas palavras do usuário (ex.: 'amanhã às 14h', 'sexta', 'dia 15', 'daqui 3 dias', "
          "'toda segunda'). Não calcule a data: copie a expressão.")


class CriarTarefa(BaseModel):
    titulo: str = Field(..., min_length=2, max_length=200, description="O que precisa ser feito, sem a data")
    prazo: str = Field("", max_length=80, description=QUANDO)
    prioridade: Prioridade = "normal"
    projeto: str = Field("", max_length=120, description="Nome do projeto, se o usuário citar")
    pessoas: list[str] = Field(default_factory=list, max_length=10, description="Pessoas ou empresas envolvidas")
    descricao: str = Field("", max_length=2000)
    subtarefa_de: str = Field("", max_length=200, description="Título ou ID da tarefa principal")
    lembrete_minutos: int = Field(-1, ge=-1, le=40320, description="Avisar tantos minutos antes; -1 = padrão")


class ListarTarefas(BaseModel):
    visao: Literal["hoje", "amanha", "semana", "atrasadas", "sem_prazo", "abertas", "concluidas"] = "abertas"
    projeto: str = Field("", max_length=120)
    cliente: str = Field("", max_length=120)
    prioridade: Literal["", "baixa", "normal", "alta", "urgente"] = ""
    busca: str = Field("", max_length=120)
    todos_os_espacos: bool = Field(False, description="true só se o usuário pedir tudo, de todos os espaços")


class AlterarTarefa(BaseModel):
    tarefa: str = Field(..., min_length=2, max_length=200, description="ID ou título da tarefa")
    titulo: str = Field("", max_length=200, description="Novo título")
    status: Literal["", "a_fazer", "em_andamento", "aguardando", "concluida", "cancelada"] = ""
    prioridade: Literal["", "baixa", "normal", "alta", "urgente"] = ""
    prazo: str = Field("", max_length=80, description=QUANDO + " Use 'sem prazo' para remover.")
    projeto: str = Field("", max_length=120)
    descricao: str = Field("", max_length=2000)


class ExcluirTarefa(BaseModel):
    tarefa: str = Field(..., min_length=2, max_length=200, description="ID ou título da tarefa")


def parse_when(text: str) -> tuple[date | None, time | None, time | None, str | None]:
    parsed = dates.parse_day(text)
    if not parsed.found:
        raise ToolError(f"Não entendi a data “{text}”. Peça ao usuário um dia ou horário mais claro.")
    return parsed.day, parsed.at, parsed.end, parsed.rrule


def resolve(service: ProductivityService, name: str, types: tuple[str, ...], what: str) -> str:
    try:
        return service.links.find(name, types)["id"]
    except NotFound as exc:
        hint = ""
        if "projeto" in what:
            hint = (" Se é um projeto novo, crie-o antes com criar_projeto e repita esta chamada, ou crie a "
                    "tarefa sem projeto.")
        raise ToolError(f"Não encontrei {what} “{name}”.{hint}") from exc
    except ValueError as exc:
        raise ToolError(str(exc)) from exc


def resolve_people(service: ProductivityService, names: list[str]) -> tuple[list[str], list[str]]:
    found, missing = [], []
    for name in names:
        try:
            found.append(service.links.find(name, ("person", "organization"))["id"])
        except (NotFound, ValueError):
            missing.append(name)
    return found, missing


def brief(t: dict) -> dict:
    return {"id": t["id"], "titulo": t["title"], "prazo": t["due_label"] or "sem prazo",
            "data": t["due_day"], "hora": t["due_time"], "prioridade": t["priority_label"],
            "status": t["status_label"], "atrasada": t["overdue"], "projeto": t["project_title"],
            "pessoas": [p["title"] for p in t["people"]], "repete": t["rrule_label"]}


def register(registry: ToolRegistry, service: ProductivityService) -> None:
    tasks = service.tasks

    def scope(ctx: ToolContext, text: str):
        return service.memory.scope_for(ctx.conversation_id, text)

    def actor(ctx: ToolContext) -> str:
        return "ai" if ctx.requested_by == "ai" else "user"

    def find(ctx: ToolContext, ref: str, include_done: bool = True) -> dict:
        try:
            return tasks.find(ref, include_done=include_done, scope=scope(ctx, ref))
        except NotFound as exc:
            raise ToolError(f"Não encontrei a tarefa “{ref}”.") from exc
        except ValueError as exc:
            raise ToolError(str(exc)) from exc

    async def criar(ctx: ToolContext, a: CriarTarefa) -> ToolOutcome:
        day = at = rrule = None
        if a.prazo.strip():
            day, at, _, rrule = parse_when(a.prazo)
        project_id = resolve(service, a.projeto, ("project",), "o projeto") if a.projeto.strip() else None
        parent_id = find(ctx, a.subtarefa_de, include_done=False)["id"] if a.subtarefa_de.strip() else None
        people, missing = resolve_people(service, a.pessoas)
        minutes = a.lembrete_minutos if a.lembrete_minutos >= 0 else (
            0 if at and service.settings.get_all()["tasks.remind_timed"] else None)
        current = scope(ctx, a.titulo)
        space_id = current.space_id if current and not project_id and not parent_id else None
        task = tasks.create(a.titulo, description=a.descricao, priority=PRIORITY[a.prioridade], due_day=day,
                            due_time=at, project_id=project_id, parent_id=parent_id, people=people, rrule=rrule,
                            reminder_minutes=minutes, space_id=space_id, actor=actor(ctx))
        service.changed("tasks")
        result = brief(task)
        if missing:
            result["pessoas_nao_encontradas"] = missing
        return ToolOutcome(result, undo={"id": task["id"]})

    async def desfazer_criar(payload: dict) -> None:
        tasks.delete(payload["id"])
        service.changed("tasks")

    async def listar(ctx: ToolContext, a: ListarTarefas) -> ToolOutcome:
        items = tasks.list(
            VIEWS[a.visao], query=a.busca,
            project_id=resolve(service, a.projeto, ("project",), "o projeto") if a.projeto.strip() else None,
            client_id=resolve(service, a.cliente, ("organization", "person"), "o cliente")
            if a.cliente.strip() else None,
            priority=PRIORITY.get(a.prioridade),
            scope=None if a.todos_os_espacos else scope(ctx, f"{a.busca} {a.projeto} {a.cliente}"))
        return ToolOutcome({"total": len(items), "tarefas": [brief(t) for t in items[:40]]})

    async def alterar(ctx: ToolContext, a: AlterarTarefa) -> ToolOutcome:
        task = find(ctx, a.tarefa)
        changes: dict = {}
        if a.titulo.strip():
            changes["title"] = a.titulo
        if a.descricao.strip():
            changes["description"] = a.descricao
        if a.status:
            changes["status"] = STATUS[a.status]
        if a.prioridade:
            changes["priority"] = PRIORITY[a.prioridade]
        if a.projeto.strip():
            changes["project_id"] = resolve(service, a.projeto, ("project",), "o projeto")
        if a.prazo.strip().lower() in ("sem prazo", "remover", "nenhum"):
            changes.update(due_day=None, due_time=None, rrule=None)
        elif a.prazo.strip():
            day, at, _, rrule = parse_when(a.prazo)
            changes["due_day"] = day
            if at is not None:
                changes["due_time"] = at
            if rrule:
                changes["rrule"] = rrule
        if not changes:
            raise ToolError("Nada para alterar na tarefa.")
        snapshot = tasks.snapshot(task["id"])
        before = {r[0] for r in tasks.conn.execute("SELECT node_id FROM task")}
        try:
            updated = tasks.update(task["id"], changes, actor=actor(ctx))
        except LockedError as exc:
            raise ToolError("Esse campo foi corrigido pelo próprio usuário e não pode ser alterado pela IA.") from exc
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        spawned = [r[0] for r in tasks.conn.execute("SELECT node_id FROM task") if r[0] not in before]
        service.changed("tasks")
        return ToolOutcome(brief(updated), undo={"snapshot": snapshot, "spawned": spawned})

    async def desfazer_alterar(payload: dict) -> None:
        for task_id in payload["spawned"]:
            try:
                tasks.delete(task_id)
            except NotFound:
                pass
        tasks.restore_snapshot(payload["snapshot"])
        service.changed("tasks")

    async def excluir(ctx: ToolContext, a: ExcluirTarefa) -> ToolOutcome:
        task = find(ctx, a.tarefa)
        payload = tasks.delete(task["id"], actor=actor(ctx))
        service.changed("tasks")
        return ToolOutcome({"id": task["id"], "titulo": task["title"], "excluida": True}, undo=payload)

    async def desfazer_excluir(payload: dict) -> None:
        tasks.restore(payload)
        service.changed("tasks")

    def title(ref: str) -> str:
        return service.links.title(ref) or ref

    registry.register(ToolSpec(
        "criar_tarefa", "Cria uma tarefa ou subtarefa na lista do usuário (ex.: 'preciso ligar para o João "
        "amanhã'). Passe a data nas palavras do usuário no campo prazo.", CriarTarefa, "criar_tarefa", "write",
        criar, lambda a: f"Criar tarefa “{a.titulo}”" + (f" para {a.prazo}" if a.prazo else ""),
        undo=desfazer_criar))
    registry.register(ToolSpec(
        "listar_tarefas", "Consulta as tarefas do usuário: de hoje, de amanhã, da semana, atrasadas, por projeto, "
        "cliente ou prioridade.", ListarTarefas, "consultar_memoria", "read", listar,
        lambda a: f"Consultar tarefas ({a.visao})"))
    registry.register(ToolSpec(
        "alterar_tarefa", "Altera ou conclui uma tarefa existente (status, prazo, prioridade, título, projeto).",
        AlterarTarefa, "alterar_tarefa", "write", alterar,
        lambda a: f"Alterar tarefa “{title(a.tarefa)}”", undo=desfazer_alterar))
    registry.register(ToolSpec(
        "excluir_tarefa", "Exclui uma tarefa e as suas subtarefas.", ExcluirTarefa, "excluir_dados", "write",
        excluir, lambda a: f"Excluir a tarefa “{title(a.tarefa)}”", undo=desfazer_excluir))
