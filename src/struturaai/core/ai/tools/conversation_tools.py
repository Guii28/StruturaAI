"""Ferramentas sobre conversas: buscar, listar, renomear e excluir (com desfazer)."""

from __future__ import annotations

from pydantic import BaseModel, Field

from struturaai.core.ai.tools.base import ToolContext, ToolError, ToolOutcome, ToolRegistry, ToolSpec
from struturaai.core.events import EventBus
from struturaai.core.repositories.conversations import ConversationRepository, NotFoundError


class BuscarConversas(BaseModel):
    consulta: str = Field(..., min_length=1, max_length=200,
                          description="Palavras a procurar nas conversas anteriores")
    limite: int = Field(8, ge=1, le=20, description="Quantidade máxima de trechos")


class ListarConversas(BaseModel):
    limite: int = Field(10, ge=1, le=50, description="Quantidade de conversas recentes")


class RenomearConversa(BaseModel):
    titulo: str = Field(..., min_length=1, max_length=200, description="Novo título")
    conversa_id: str | None = Field(None, description="ID da conversa; vazio = conversa atual")


class ExcluirConversa(BaseModel):
    conversa_id: str = Field(..., description="ID da conversa a excluir (obtido em listar_conversas)")


def register(registry: ToolRegistry, conversations: ConversationRepository, bus: EventBus,
             is_streaming: callable) -> None:
    async def buscar(ctx: ToolContext, a: BuscarConversas) -> ToolOutcome:
        hits = conversations.search(a.consulta, limit=a.limite)
        return ToolOutcome({"resultados": [
            {"conversa_id": h["conversation_id"], "conversa": h["conversation_title"], "papel": h["role"],
             "data": h["created_at"][:16].replace("T", " "), "trecho": h["snippet"]} for h in hits],
            "total": len(hits)})

    async def listar(ctx: ToolContext, a: ListarConversas) -> ToolOutcome:
        items = conversations.list(limit=a.limite)
        return ToolOutcome({"conversas": [
            {"conversa_id": c["id"], "titulo": c["title"], "mensagens": c["message_count"],
             "ultima_mensagem": (c["last_message_at"] or c["created_at"])[:16].replace("T", " ")}
            for c in items]})

    async def renomear(ctx: ToolContext, a: RenomearConversa) -> ToolOutcome:
        cid = a.conversa_id or ctx.conversation_id
        if not cid:
            raise ToolError("Nenhuma conversa indicada.")
        try:
            before = conversations.title_state(cid)
            conv = conversations.rename(cid, a.titulo)
        except NotFoundError as exc:
            raise ToolError("Conversa não encontrada.") from exc
        bus.emit("conversation.changed", {"conversation": conv})
        return ToolOutcome({"conversa_id": cid, "titulo_anterior": before["title"], "titulo": conv["title"]},
                           undo={"conversa_id": cid, "estado": before})

    async def desfazer_renomear(payload: dict) -> None:
        conv = conversations.restore_title_state(payload["conversa_id"], payload["estado"])
        bus.emit("conversation.changed", {"conversation": conv})

    async def excluir(ctx: ToolContext, a: ExcluirConversa) -> ToolOutcome:
        if is_streaming(a.conversa_id) and (ctx.requested_by == "ai" or a.conversa_id == ctx.conversation_id):
            raise ToolError("Não é possível excluir uma conversa enquanto ela recebe uma resposta.")
        try:
            title = conversations.get(a.conversa_id)["title"]
            conversations.delete(a.conversa_id)
        except NotFoundError as exc:
            raise ToolError("Conversa não encontrada.") from exc
        bus.emit("conversation.deleted", {"id": a.conversa_id})
        return ToolOutcome({"conversa_id": a.conversa_id, "titulo": title, "excluida": True},
                           undo={"conversa_id": a.conversa_id})

    async def desfazer_excluir(payload: dict) -> None:
        conv = conversations.restore(payload["conversa_id"])
        bus.emit("conversation.changed", {"conversation": conv})

    def _title(cid: str | None) -> str:
        try:
            return conversations.get(cid, include_deleted=True)["title"] if cid else "conversa atual"
        except NotFoundError:
            return cid or ""

    registry.register(ToolSpec(
        "buscar_conversas", "Procura palavras nas conversas anteriores com o usuário e devolve trechos.",
        BuscarConversas, "consultar_memoria", "read", buscar,
        lambda a: f"Buscar nas conversas: “{a.consulta}”"))
    registry.register(ToolSpec(
        "listar_conversas", "Lista as conversas mais recentes, com seus IDs e títulos.",
        ListarConversas, "consultar_memoria", "read", listar, lambda a: "Listar conversas recentes"))
    registry.register(ToolSpec(
        "renomear_conversa", "Renomeia uma conversa (por padrão, a conversa atual).",
        RenomearConversa, "organizar_conversas", "write", renomear,
        lambda a: (f"Renomear “{_title(a.conversa_id)}” para “{a.titulo}”" if a.conversa_id
                   else f"Renomear esta conversa para “{a.titulo}”"), undo=desfazer_renomear))
    registry.register(ToolSpec(
        "excluir_conversa", "Exclui uma conversa. Exige o ID obtido em listar_conversas ou buscar_conversas.",
        ExcluirConversa, "excluir_dados", "write", excluir,
        lambda a: f"Excluir a conversa “{_title(a.conversa_id)}”", undo=desfazer_excluir))
