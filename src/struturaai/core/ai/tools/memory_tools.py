"""Ferramentas de memória: buscar, consultar cadastro, salvar, relacionar, corrigir, excluir e mesclar."""

from __future__ import annotations

from typing import Literal

import orjson
from pydantic import BaseModel, Field

from struturaai.core.ai.tools.base import ToolContext, ToolError, ToolOutcome, ToolRegistry, ToolSpec
from struturaai.core.memory.extractor import Extraction, XEntity, XFact, XRelation
from struturaai.core.memory.service import MemoryService
from struturaai.core.memory.store import TYPE_LABELS, LockedError, NotFound

TipoEntidade = Literal["pessoa", "empresa", "projeto", "local", "assunto"]
TipoFato = Literal["fato", "preferencia", "decisao", "ideia", "contato", "pendencia", "compromisso", "anotacao"]
Relacao = Literal["trabalha_em", "dono_de", "socio_de", "cliente_de", "participa_de", "parte_de", "fica_em",
                  "parente_de", "conhece", "responsavel_por", "relacionado_a"]


class BuscarMemoria(BaseModel):
    consulta: str = Field(..., min_length=1, max_length=300, description="O que procurar na memória do usuário")
    limite: int = Field(8, ge=1, le=20)
    todos_os_espacos: bool = Field(False, description="true só se o usuário pedir para buscar em todos os espaços")


class ObterCadastro(BaseModel):
    nome: str = Field(..., min_length=1, max_length=120,
                      description="Nome (ou apelido) da pessoa, empresa, projeto, local ou assunto")


class SalvarMemoria(BaseModel):
    texto: str = Field(..., min_length=3, max_length=600,
                       description="Frase completa e independente, ex.: 'Deivis prefere reuniões pela manhã.'")
    tipo: TipoFato = Field("fato", description="Tipo da informação")
    sobre: str = Field("", max_length=120, description="Nome da entidade a que se refere; vazio = o próprio usuário")
    sobre_tipo: TipoEntidade = Field("pessoa", description="Tipo da entidade em 'sobre'")
    chave: str = Field("", max_length=60, description="Atributo que pode mudar (telefone, email, cargo...), ou vazio")


class Relacionar(BaseModel):
    origem: str = Field(..., min_length=1, max_length=120)
    origem_tipo: TipoEntidade = "pessoa"
    relacao: Relacao
    destino: str = Field(..., min_length=1, max_length=120)
    destino_tipo: TipoEntidade = "empresa"


class CorrigirMemoria(BaseModel):
    memoria_id: str = Field(..., description="ID da memória (obtido em buscar_memoria)")
    novo_texto: str = Field(..., min_length=3, max_length=600)


class ExcluirMemoria(BaseModel):
    item_id: str = Field(..., description="ID da memória ou do cadastro (obtido em buscar_memoria)")


class Mesclar(BaseModel):
    manter_id: str
    mesclar_id: str


def register(registry: ToolRegistry, memory: MemoryService) -> None:
    store = memory.store

    async def buscar(ctx: ToolContext, a: BuscarMemoria) -> ToolOutcome:
        scope = None if a.todos_os_espacos else memory.scope_for(ctx.conversation_id, a.consulta)
        hits = await memory.search.search(a.consulta, limit=a.limite, scope=scope,
                                          semantic_min=memory.settings.get_all()["memory.semantic_threshold"])
        return ToolOutcome({"resultados": [
            {"id": h.id, "tipo": TYPE_LABELS.get(h.type, h.type) if h.type != "memory" else h.title,
             "titulo": h.subject_title if h.type == "memory" else h.title, "texto": h.text} for h in hits],
            "total": len(hits)})

    async def obter(ctx: ToolContext, a: ObterCadastro) -> ToolOutcome:
        found = store.find_by_alias(a.nome) or store.candidates(a.nome, limit=1)
        if not found:
            raise ToolError(f"Nada cadastrado com o nome “{a.nome}”.")
        n = found[0]
        return ToolOutcome({
            "id": n["id"], "nome": n["title"], "tipo": n["type_label"], "descricao": n["summary"],
            "apelidos": [x for x in store.aliases(n["id"]) if x != n["title"]],
            "informacoes": [{"id": m["id"], "texto": m["text"], "tipo": m["kind_label"],
                             "status": m["status"]} for m in store.memories_of(n["id"])][:30],
            "relacoes": [f"{r['label']} {r['other_title']} ({r['other_type_label']})"
                         for r in store.relations(n["id"]) if r["other_type"] != "conversation"][:30],
            **{k: v for hook in memory.profile_hooks for k, v in hook(n["id"]).items()}})

    def _apply(ctx: ToolContext, ex: Extraction) -> ToolOutcome:
        res = memory.ingestor.apply(ex, source_message_id=None, conversation_id=None, min_confidence=0.0,
                                    actor="ai" if ctx.requested_by == "ai" else "user",
                                    space_id=memory.space_of_conversation(ctx.conversation_id))
        memory.changed("tool")
        memory.jobs.wake()
        return ToolOutcome({"salvo": res.changed, "novas_informacoes": len(res.facts_created),
                            "ja_conhecidas": len(res.facts_reinforced), "novos_cadastros": len(res.entities_created),
                            "novas_relacoes": len(res.edges_created)},
                           undo=res.to_dict())

    async def salvar(ctx: ToolContext, a: SalvarMemoria) -> ToolOutcome:
        ents = [XEntity(nome=a.sobre, tipo=a.sobre_tipo, descricao="")] if a.sobre.strip() else []
        return _apply(ctx, Extraction(relevante=True, entidades=ents, fatos=[XFact(
            tipo=a.tipo, sujeito=a.sobre, texto=a.texto, chave=a.chave, confianca=1.0)]))

    async def relacionar(ctx: ToolContext, a: Relacionar) -> ToolOutcome:
        return _apply(ctx, Extraction(relevante=True, entidades=[
            XEntity(nome=a.origem, tipo=a.origem_tipo), XEntity(nome=a.destino, tipo=a.destino_tipo)],
            relacoes=[XRelation(origem=a.origem, relacao=a.relacao, destino=a.destino)]))

    async def desfazer_ingest(payload: dict) -> None:
        store.revert_ingest(payload)
        memory.changed("undo")

    async def corrigir(ctx: ToolContext, a: CorrigirMemoria) -> ToolOutcome:
        try:
            before = store.memory(a.memoria_id)
            store.update_memory(a.memoria_id, {"text": a.novo_texto}, actor=ctx.requested_by)
        except NotFound as exc:
            raise ToolError("Memória não encontrada.") from exc
        except LockedError as exc:
            raise ToolError(
                "Essa informação foi corrigida pelo próprio usuário e não pode ser alterada pela IA.") from exc
        memory.changed("tool")
        return ToolOutcome({"id": a.memoria_id, "texto_anterior": before["text"], "texto": a.novo_texto},
                           undo={"id": a.memoria_id, "text": before["text"], "locked": before["locked_fields"]})

    async def desfazer_corrigir(payload: dict) -> None:
        store.update_memory(payload["id"], {"text": payload["text"]}, actor="user")
        store.conn.execute("UPDATE node SET locked_fields=? WHERE id=?",
                           (orjson.dumps(payload["locked"]).decode(), payload["id"]))
        memory.changed("undo")

    async def excluir(ctx: ToolContext, a: ExcluirMemoria) -> ToolOutcome:
        try:
            n = store.node(a.item_id)
            if n["type"] == "conversation":
                raise ToolError("Use excluir_conversa para conversas.")
            undo = store.delete_node(a.item_id, actor=ctx.requested_by)
        except NotFound as exc:
            raise ToolError("Item não encontrado.") from exc
        memory.changed("deleted")
        return ToolOutcome({"id": a.item_id, "titulo": n["title"], "excluido": True}, undo=undo)

    async def desfazer_excluir(payload: dict) -> None:
        store.restore(payload)
        memory.changed("undo")

    async def mesclar(ctx: ToolContext, a: Mesclar) -> ToolOutcome:
        try:
            keep, other = store.node(a.manter_id), store.node(a.mesclar_id)
            undo = store.merge(a.manter_id, a.mesclar_id, actor=ctx.requested_by)
        except NotFound as exc:
            raise ToolError("Cadastro não encontrado.") from exc
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        memory.changed("merged")
        return ToolOutcome({"mantido": keep["title"], "mesclado": other["title"]}, undo=undo)

    async def desfazer_mesclar(payload: dict) -> None:
        store.unmerge(payload)
        memory.changed("undo")

    def _title(nid: str) -> str:
        try:
            return store.node(nid, include_deleted=True)["title"]
        except NotFound:
            return nid

    registry.register(ToolSpec(
        "buscar_memoria", "Busca na memória do usuário (pessoas, empresas, projetos, fatos, preferências e "
        "decisões que ele registrou). Use antes de responder sobre algo que o usuário já contou.",
        BuscarMemoria, "consultar_memoria", "read", buscar, lambda a: f"Buscar na memória: “{a.consulta}”"))
    registry.register(ToolSpec(
        "obter_cadastro", "Mostra a ficha de uma pessoa, empresa, projeto, local ou assunto: informações, contatos, "
        "projetos, espaços e pendências. Use para \"o que preciso resolver com X?\".",
        ObterCadastro, "consultar_memoria", "read", obter, lambda a: f"Consultar cadastro de “{a.nome}”"))
    registry.register(ToolSpec(
        "salvar_memoria", "Salva uma informação duradoura que o usuário pediu para lembrar (fato, preferência, "
        "decisão, ideia, contato).", SalvarMemoria, "salvar_memoria", "write", salvar,
        lambda a: f"Salvar na memória: “{a.texto}”", undo=desfazer_ingest))
    registry.register(ToolSpec(
        "relacionar", "Registra uma relação entre duas entidades (ex.: pessoa trabalha em empresa).",
        Relacionar, "atualizar_cadastros", "write", relacionar,
        lambda a: f"Relacionar “{a.origem}” e “{a.destino}”", undo=desfazer_ingest))
    registry.register(ToolSpec(
        "corrigir_memoria", "Corrige o texto de uma memória existente quando o usuário informar uma correção.",
        CorrigirMemoria, "salvar_memoria", "write", corrigir,
        lambda a: f"Corrigir memória para “{a.novo_texto}”", undo=desfazer_corrigir))
    registry.register(ToolSpec(
        "excluir_memoria", "Exclui uma memória ou um cadastro (pessoa, empresa...). Exige o ID.",
        ExcluirMemoria, "excluir_dados", "write", excluir, lambda a: f"Excluir “{_title(a.item_id)}” da memória",
        undo=desfazer_excluir))
    registry.register(ToolSpec(
        "mesclar_cadastros", "Junta dois cadastros que são a mesma coisa.", Mesclar, "atualizar_cadastros",
        "write", mesclar, lambda a: f"Mesclar “{_title(a.mesclar_id)}” em “{_title(a.manter_id)}”",
        undo=desfazer_mesclar, hidden=True))

