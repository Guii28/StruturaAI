"""Ferramentas de conteúdo da IA. Leitura responde a partir dos dados; escrita organiza a produção.

Nenhuma ferramenta publica em rede social: marcar como “Publicado” só registra o que o usuário fez.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel, Field

from struturaai.core.ai.tools.base import ToolContext, ToolError, ToolOutcome, ToolRegistry, ToolSpec
from struturaai.core.content.store import ContentStore
from struturaai.core.memory.store import LockedError, NotFound
from struturaai.core.memory.text import normalize
from struturaai.core.org.store import DuplicateError

Visao = Literal["todos", "aguardando_aprovacao", "publicar_esta_semana", "atrasados", "sem_roteiro", "publicados",
                "em_andamento"]
_VIEW = {"todos": "all", "aguardando_aprovacao": "awaiting_approval", "publicar_esta_semana": "week",
         "atrasados": "overdue", "sem_roteiro": "no_script", "publicados": "published", "em_andamento": "open"}
# nome do argumento da ferramenta -> campo do conteúdo
_ARGS = {"titulo": "title", "plataforma": "platform", "formato": "format", "tipo": "content_type",
         "descricao": "description", "roteiro": "script", "legenda": "caption", "observacoes": "notes",
         "data_planejamento": "planned_at", "data_publicacao": "publish_at"}


class ConsultarConteudos(BaseModel):
    visao: Visao = Field("todos", description="Recorte: aguardando aprovação, a publicar nesta semana, atrasados, "
                                              "sem roteiro, publicados...")
    cliente: str = Field("", max_length=120)
    projeto: str = Field("", max_length=120)
    somente_videos: bool = Field(False, description="true quando o usuário perguntar só por vídeos")
    busca: str = Field("", max_length=120)
    todos_os_espacos: bool = Field(False, description="true só se o usuário pedir para ver todos os espaços")


class _Campos(BaseModel):
    cliente: str | None = Field(None, max_length=120, description="Nome de um cliente já cadastrado")
    projeto: str | None = Field(None, max_length=120, description="Nome de um projeto já cadastrado")
    responsavel: str | None = Field(None, max_length=120, description="Nome de uma pessoa já cadastrada")
    plataforma: str | None = Field(None, max_length=60)
    formato: str | None = Field(None, max_length=60)
    tipo: str | None = Field(None, max_length=60)
    descricao: str | None = Field(None, max_length=4000)
    roteiro: str | None = Field(None, max_length=100_000)
    legenda: str | None = Field(None, max_length=10_000)
    observacoes: str | None = Field(None, max_length=20_000)
    data_planejamento: str | None = Field(None, description="AAAA-MM-DD, com HH:MM opcional; vazio remove")
    data_publicacao: str | None = Field(None, description="AAAA-MM-DD, com HH:MM opcional; vazio remove")


class CriarConteudo(_Campos):
    titulo: str = Field(..., min_length=1, max_length=200)
    etapa: str = Field("", max_length=40, description="Etapa de produção; vazio = a primeira")


class AlterarConteudo(_Campos):
    conteudo: str = Field(..., min_length=1, max_length=200, description="ID ou título do conteúdo")
    titulo: str | None = Field(None, max_length=200, description="Novo título")


class MoverConteudo(BaseModel):
    conteudo: str = Field(..., min_length=1, max_length=200, description="ID ou título do conteúdo")
    etapa: str = Field(..., min_length=1, max_length=40)
    observacao: str = Field("", max_length=1000, description="Ex.: o que o cliente pediu para ajustar")


class ExcluirConteudo(BaseModel):
    conteudo: str = Field(..., min_length=1, max_length=200, description="ID ou título do conteúdo")


def _brief(c: dict[str, Any]) -> dict[str, Any]:
    out = {"id": c["id"], "titulo": c["title"], "etapa": c["stage_label"], "cliente": c["client_title"],
           "projeto": c["project_title"], "plataforma": c["platform"], "formato": c["format"],
           "data_publicacao": c["publish_at"], "data_planejamento": c["planned_at"],
           "responsavel": c["owner_title"], "atrasado": c["overdue"], "tem_roteiro": c["has_script"]}
    return {k: v for k, v in out.items() if v not in ("", None)}


def register(registry: ToolRegistry, store: ContentStore, changed: Callable[[str], None],
             scope_for: Callable[[str | None, str], Any] | None = None) -> None:

    def scope_of(ctx: ToolContext, text: str) -> Any:
        return scope_for(ctx.conversation_id, text) if scope_for else None

    def entity(name: str, types: tuple[str, ...], what: str) -> str:
        found = store.mem.find_by_alias(name, types)
        if not found:
            key = normalize(name)
            found = [c for c in store.mem.candidates(name, types, limit=3) if key in normalize(c["title"])]
        if not found:
            raise ToolError(f"Não há {what} cadastrado com o nome “{name}”. Cadastre antes ou confirme o nome.")
        if len({f["id"] for f in found}) > 1:
            raise ToolError(f"Há mais de um {what} parecido com “{name}”: "
                            + ", ".join(f["title"] for f in found) + ". Pergunte qual é.")
        return found[0]["id"]

    def content(ctx: ToolContext, ref: str) -> dict[str, Any]:
        found = store.find(ref)
        scope = scope_of(ctx, ref) if ctx.requested_by == "ai" else None
        if scope is not None:   # na conversa de um cliente, o título repetido de outro cliente não confunde
            found = [c for c in found if c["id"] == ref or scope.allows_node(c["id"], c["space_id"])]
        if not found:
            raise ToolError(f"Conteúdo não encontrado: “{ref}”.")
        if len(found) > 1:
            raise ToolError("Há mais de um conteúdo parecido: " + "; ".join(
                f"{c['title']} ({c['client_title'] or 'sem cliente'}, id {c['id']})" for c in found[:5])
                + ". Pergunte qual é.")
        return found[0]

    def stage_id(name: str) -> str:
        st = store.find_stage(name)
        if st is None:
            raise ToolError("Etapa desconhecida. Etapas: " + ", ".join(s["label"] for s in store.stages()))
        return st["id"]

    def values(a: _Campos) -> dict[str, Any]:
        data = a.model_dump(exclude_none=True)
        out = {field: data[arg] for arg, field in _ARGS.items() if arg in data}
        for arg, field, types, what in (("cliente", "client_id", ("organization", "person"), "cliente"),
                                        ("projeto", "project_id", ("project",), "projeto"),
                                        ("responsavel", "owner_id", ("person",), "responsável")):
            if arg in data:
                out[field] = entity(data[arg], types, what) if data[arg].strip() else None
        return out

    def run(fn: Callable[[], Any]) -> Any:
        try:
            return fn()
        except LockedError as exc:
            raise ToolError("Esse campo foi corrigido pelo próprio usuário e não pode ser alterado pela IA.") from exc
        except (ValueError, NotFound, DuplicateError) as exc:
            raise ToolError(str(exc)) from exc

    async def consultar(ctx: ToolContext, a: ConsultarConteudos) -> ToolOutcome:
        scope = None if a.todos_os_espacos else scope_of(ctx, f"{a.cliente} {a.projeto} {a.busca}".strip())
        rows = run(lambda: store.list(
            view=_VIEW[a.visao], videos_only=a.somente_videos, query=a.busca, scope=scope,
            client_id=entity(a.cliente, ("organization", "person"), "cliente") if a.cliente else None,
            project_id=entity(a.projeto, ("project",), "projeto") if a.projeto else None))
        return ToolOutcome({"total": len(rows), "conteudos": [_brief(c) for c in rows[:40]],
                            "criterio_atrasado": "data de publicação já passou e ainda não foi publicado"})

    async def criar(ctx: ToolContext, a: CriarConteudo) -> ToolOutcome:
        data = run(lambda: values(a))
        scope = scope_of(ctx, "")
        if scope is not None and not data.get("client_id") and not data.get("project_id"):
            data["space_id"] = scope.space_id   # criado numa conversa de um espaço: fica nele
        c = run(lambda: store.create(stage_id=stage_id(a.etapa) if a.etapa else None, actor=ctx.requested_by,
                                     **data))
        changed("tool")
        return ToolOutcome(_brief(c), undo={"id": c["id"]})

    async def desfazer_criar(payload: dict) -> None:
        store.delete(payload["id"])
        changed("undo")

    async def alterar(ctx: ToolContext, a: AlterarConteudo) -> ToolOutcome:
        before = content(ctx, a.conteudo)
        new = run(lambda: values(a))
        if not (a.titulo or "").strip():
            new.pop("title", None)
        if not new:
            raise ToolError("Nada para alterar.")
        after = run(lambda: store.update(before["id"], new, actor=ctx.requested_by))
        changed("tool")
        return ToolOutcome(_brief(after), undo={"id": before["id"], "values": {k: before.get(k) for k in new}})

    async def desfazer_alterar(payload: dict) -> None:
        store.update(payload["id"], payload["values"])
        changed("undo")

    async def mover(ctx: ToolContext, a: MoverConteudo) -> ToolOutcome:
        before = content(ctx, a.conteudo)
        after = run(lambda: store.move(before["id"], stage_id(a.etapa), note=a.observacao, actor=ctx.requested_by))
        changed("tool")
        return ToolOutcome({**_brief(after), "etapa_anterior": before["stage_label"]},
                           undo={"id": before["id"], "stage_id": before["stage_id"],
                                 "published_at": before["published_at"]})

    async def desfazer_mover(payload: dict) -> None:
        store.restore_stage(payload["id"], payload["stage_id"], payload["published_at"])
        changed("undo")

    async def excluir(ctx: ToolContext, a: ExcluirConteudo) -> ToolOutcome:
        c = content(ctx, a.conteudo)
        payload = run(lambda: store.delete(c["id"], actor=ctx.requested_by))
        changed("deleted")
        return ToolOutcome({"id": c["id"], "titulo": c["title"], "excluido": True}, undo=payload)

    async def desfazer_excluir(payload: dict) -> None:
        store.mem.restore(payload)
        changed("undo")

    def title_of(ref: str) -> str:
        found = store.find(ref)
        return found[0]["title"] if len(found) == 1 else ref

    for spec in (
        ToolSpec("consultar_conteudos",
                 "Consulta o calendário editorial e a produção de conteúdo: aguardando aprovação, a publicar nesta "
                 "semana, entregas atrasadas, sem roteiro, publicados.",
                 ConsultarConteudos, "consultar_memoria", "read", consultar,
                 describe=lambda a: "Consultar conteúdos"),
        ToolSpec("criar_conteudo", "Cria um conteúdo (vídeo, post, campanha) no fluxo de produção.",
                 CriarConteudo, "gerenciar_conteudos", "write", criar,
                 describe=lambda a: f"Criar o conteúdo “{a.titulo}”", undo=desfazer_criar),
        ToolSpec("alterar_conteudo", "Altera dados de um conteúdo (roteiro, legenda, datas, responsável...).",
                 AlterarConteudo, "gerenciar_conteudos", "write", alterar,
                 describe=lambda a: f"Alterar o conteúdo “{title_of(a.conteudo)}”", undo=desfazer_alterar),
        ToolSpec("mover_conteudo",
                 "Move um conteúdo para outra etapa de produção (aprovar, pedir ajuste, marcar como publicado). "
                 "Não publica nada em rede social.",
                 MoverConteudo, "gerenciar_conteudos", "write", mover,
                 describe=lambda a: f"Mover “{title_of(a.conteudo)}” para {a.etapa}", undo=desfazer_mover),
        ToolSpec("excluir_conteudo", "Exclui um conteúdo.", ExcluirConteudo, "excluir_dados", "write", excluir,
                 describe=lambda a: f"Excluir o conteúdo “{title_of(a.conteudo)}”", undo=desfazer_excluir),
    ):
        registry.register(spec)
