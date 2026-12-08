"""Ferramentas internas da IA: registro, permissões, confirmação, auditoria e desfazer.

Fluxo de uma chamada:
  modelo pede a ferramenta → argumentos validados (Pydantic) → modo da categoria
  (permitido | confirmar | bloqueado) → execução → registro em `operation` (com dados para
  desfazer quando possível) → resultado devolvido ao modelo.

A confirmação só vem de um clique do usuário (RPC `actions.decide`). Sem resposta, a ação não
acontece.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from struturaai.core.ai.permissions import BY_CODE as CATEGORY_BY_CODE
from struturaai.core.ai.permissions import PermissionService
from struturaai.core.events import EventBus
from struturaai.core.repositories.operations import OperationRepository

log = logging.getLogger(__name__)

CONFIRM_TIMEOUT_S = 600


class ToolError(Exception):
    """Falha esperada da ferramenta; a mensagem é devolvida ao modelo e mostrada ao usuário."""


@dataclass
class ToolContext:
    conversation_id: str | None = None
    message_id: str | None = None
    requested_by: Literal["ai", "user"] = "ai"


@dataclass
class ToolOutcome:
    result: dict[str, Any]
    undo: dict[str, Any] | None = None


Handler = Callable[[ToolContext, Any], Awaitable[ToolOutcome]]
UndoHandler = Callable[[dict[str, Any]], Awaitable[None]]


@dataclass
class ToolSpec:
    name: str
    description: str
    params: type[BaseModel]
    category: str
    effect: Literal["read", "write", "external"]
    handler: Handler
    describe: Callable[[Any], str]          # frase curta para auditoria e confirmação
    undo: UndoHandler | None = None
    hidden: bool = False                    # disponível só para ações do usuário, não para a IA

    def ollama_schema(self) -> dict[str, Any]:
        schema = _clean_schema(self.params.model_json_schema())
        return {"type": "function", "function": {"name": self.name, "description": self.description,
                                                 "parameters": schema}}


def _clean_schema(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _clean_schema(v) for k, v in obj.items() if k != "title"}
    if isinstance(obj, list):
        return [_clean_schema(v) for v in obj]
    return obj


@dataclass
class ToolCallRecord:
    name: str
    label: str
    status: str            # done | failed | denied | blocked | invalid
    operation_id: str | None = None
    error: str | None = None
    result: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "label": self.label, "status": self.status,
                "operation_id": self.operation_id, "error": self.error}


# nomes que os modelos trocam entre si (ex.: "titulo" numa ferramenta que pede "nome")
_ALIASES: dict[str, tuple[str, ...]] = {
    "nome": ("titulo", "title", "name"),
    "titulo": ("nome", "title", "name"),
    "descricao": ("description", "detalhes", "observacao"),
}


def _with_aliases(model: type[BaseModel], raw: Any) -> Any:
    if not isinstance(raw, dict):
        return raw or {}
    out = dict(raw)
    for key, others in _ALIASES.items():
        if key in model.model_fields and key not in out:
            for alt in others:
                if alt in out and alt not in model.model_fields:
                    out[key] = out.pop(alt)
                    break
    return out


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if spec.category not in CATEGORY_BY_CODE:
            raise ValueError(f"categoria desconhecida: {spec.category}")
        if spec.name in self._tools:
            raise ValueError(f"ferramenta duplicada: {spec.name}")
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def for_model(self, categories: set[str] | frozenset[str] | None = None) -> list[dict[str, Any]]:
        """Definições enviadas ao modelo; `categories` limita às categorias pedidas (None = todas)."""
        return [t.ollama_schema() for t in self._tools.values()
                if not t.hidden and (categories is None or t.category in categories)]

    def categories(self) -> set[str]:
        return {t.category for t in self._tools.values()}

    def names(self) -> list[str]:
        return sorted(self._tools)


class ToolExecutor:
    def __init__(self, registry: ToolRegistry, permissions: PermissionService,
                 operations: OperationRepository, bus: EventBus) -> None:
        self.registry = registry
        self._perm = permissions
        self._ops = operations
        self._bus = bus
        self._pending: dict[str, asyncio.Future[bool]] = {}

    @property
    def pending_ids(self) -> list[str]:
        return list(self._pending)

    async def execute(self, name: str, raw_args: Any, ctx: ToolContext) -> ToolCallRecord:
        spec = self.registry.get(name)
        if spec is None or (spec.hidden and ctx.requested_by == "ai"):
            return ToolCallRecord(name, name, "invalid", error=f"Ferramenta inexistente: {name}")
        try:
            args = spec.params.model_validate(_with_aliases(spec.params, raw_args))
        except ValidationError as exc:
            first = exc.errors()[0]
            where = ".".join(str(x) for x in first.get("loc", ()))
            fields = ", ".join(spec.params.model_fields)
            return ToolCallRecord(name, spec.description, "invalid",
                                  error=f"Argumentos inválidos ({where}: {first.get('msg')}). Campos desta "
                                        f"ferramenta: {fields}. Corrija e chame de novo.")
        label = spec.describe(args)
        # Ações do próprio usuário (cliques na interface) não passam pela central de permissões,
        # mas ficam registradas. Ações da IA sempre passam.
        mode = "allow" if ctx.requested_by == "user" else self._perm.mode(spec.category)
        args_dump = args.model_dump(mode="json")
        common = dict(tool=name, category=spec.category, label=label, args=args_dump,
                      requested_by=ctx.requested_by, conversation_id=ctx.conversation_id,
                      message_id=ctx.message_id)

        if mode == "block":
            op = self._ops.create(**common, decision="blocked", status="blocked")
            self._bus.emit("action.recorded", {"operation": op})
            return ToolCallRecord(name, label, "blocked", op["id"],
                                  error="Ação bloqueada pela central de permissões do usuário.")

        decision = "allowed"
        if mode == "confirm":
            op = self._ops.create(**common, decision="pending", status="pending")
            approved = await self._ask(op)
            if not approved:
                op = self._ops.finish(op["id"], status="denied", decision="denied")
                self._bus.emit("action.recorded", {"operation": op})
                return ToolCallRecord(name, label, "denied", op["id"], error="O usuário não autorizou a ação.")
            decision = "confirmed"
            op_id = op["id"]
        else:
            op_id = self._ops.create(**common, decision="allowed", status="running")["id"]

        try:
            outcome = await spec.handler(ctx, args)
        except ToolError as exc:
            op = self._ops.finish(op_id, status="failed", decision=decision, error=str(exc))
            self._bus.emit("action.recorded", {"operation": op})
            return ToolCallRecord(name, label, "failed", op_id, error=str(exc))
        except Exception as exc:  # noqa: BLE001
            log.exception("falha na ferramenta %s", name)
            op = self._ops.finish(op_id, status="failed", decision=decision, error=type(exc).__name__)
            self._bus.emit("action.recorded", {"operation": op})
            return ToolCallRecord(name, label, "failed", op_id, error="Erro interno ao executar a ação.")
        op = self._ops.finish(op_id, status="done", decision=decision, result=outcome.result,
                              undo_payload=outcome.undo if spec.undo else None)
        self._bus.emit("action.recorded", {"operation": op})
        return ToolCallRecord(name, label, "done", op_id, result=outcome.result)

    async def _ask(self, op: dict[str, Any]) -> bool:
        fut: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
        self._pending[op["id"]] = fut
        self._bus.emit("action.confirm_required", {"operation": op})
        try:
            return await asyncio.wait_for(fut, CONFIRM_TIMEOUT_S)
        except TimeoutError:
            return False
        except asyncio.CancelledError:  # resposta interrompida: a ação não acontece
            op = self._ops.finish(op["id"], status="denied", decision="denied")
            self._bus.emit("action.recorded", {"operation": op})
            raise
        finally:
            self._pending.pop(op["id"], None)
            self._bus.emit("action.confirm_closed", {"operation_id": op["id"]})

    def decide(self, operation_id: str, approve: bool) -> bool:
        fut = self._pending.get(operation_id)
        if fut is None or fut.done():
            return False
        fut.set_result(bool(approve))
        return True

    async def undo(self, operation_id: str) -> dict[str, Any]:
        op = self._ops.get(operation_id)
        spec = self.registry.get(op["tool"])
        if not op["can_undo"] or spec is None or spec.undo is None:
            raise ToolError("Esta ação não pode ser desfeita.")
        payload = self._ops.undo_payload(operation_id)
        await spec.undo(payload)
        op = self._ops.mark_undone(operation_id)
        self._bus.emit("action.recorded", {"operation": op})
        return op
