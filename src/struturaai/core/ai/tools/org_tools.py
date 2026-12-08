"""Ferramentas da organização: cadastros (pessoas e empresas), espaços e projetos.

Toda escrita é auditada pelo ToolExecutor e pode ser desfeita. A IA nunca sobrescreve o que o usuário
corrigiu (campos e contatos travados) e não cria espaço duplicado: com nome parecido, pergunta antes.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from struturaai.core.ai.tools.base import ToolContext, ToolError, ToolOutcome, ToolRegistry, ToolSpec
from struturaai.core.memory.store import LockedError, NotFound
from struturaai.core.org.service import OrgService
from struturaai.core.org.store import PRIORITIES, DuplicateError

TipoCadastro = Literal["pessoa", "empresa"]
TipoEspaco = Literal["cliente", "empresa", "projeto", "pessoal", "estudos", "grupo", "outro"]
Prioridade = Literal["baixa", "normal", "alta", "urgente"]
TYPE_MAP = {"pessoa": "person", "empresa": "organization"}
SPACE_MAP = {"cliente": "client", "empresa": "company", "projeto": "project", "pessoal": "personal",
             "estudos": "study", "grupo": "group", "outro": "other"}
PRIO_MAP = dict(zip(("baixa", "normal", "alta", "urgente"), PRIORITIES, strict=True))
DATE = "Data no formato AAAA-MM-DD (converta datas relativas usando a data atual), ou vazio"


class CriarCadastro(BaseModel):
    nome: str = Field(..., min_length=1, max_length=120)
    tipo: TipoCadastro = "pessoa"
    descricao: str = Field("", max_length=400)
    categoria: str = Field("", max_length=60, description="Ex.: Cliente, Fornecedor, Amigo, Parceiro")
    cliente: bool = Field(False, description="true se a empresa é cliente do usuário")
    telefone: str = Field("", max_length=40)
    email: str = Field("", max_length=120)
    endereco: str = Field("", max_length=200)


class AtualizarCadastro(BaseModel):
    nome: str = Field(..., min_length=1, max_length=120, description="Nome ou apelido de quem será atualizado")
    telefone: str = Field("", max_length=40, description="Novo telefone (o anterior continua guardado)")
    email: str = Field("", max_length=120)
    endereco: str = Field("", max_length=200)
    site: str = Field("", max_length=200)
    categoria: str = Field("", max_length=60)
    descricao: str = Field("", max_length=400)
    cliente: bool | None = None


class CriarEspaco(BaseModel):
    nome: str = Field(..., min_length=1, max_length=120)
    tipo: TipoEspaco = "outro"
    setor: str = Field("", max_length=80, description="Nome do setor (criado se não existir), ou vazio")
    descricao: str = Field("", max_length=400)
    confirmado: bool = Field(False, description="true só depois de o usuário confirmar que é um espaço diferente "
                                                "de um parecido que já existe")


class AdicionarAoEspaco(BaseModel):
    espaco: str = Field(..., min_length=1, max_length=120)
    nome: str = Field(..., min_length=1, max_length=120, description="Pessoa, empresa ou projeto")


class CriarProjeto(BaseModel):
    nome: str = Field(..., min_length=1, max_length=200)
    descricao: str = Field("", max_length=1000)
    cliente: str = Field("", max_length=120, description="Empresa ou pessoa cliente, ou vazio")
    espaco: str = Field("", max_length=120, description="Espaço onde o projeto fica, ou vazio")
    responsaveis: list[str] = Field(default_factory=list, max_length=10)
    inicio: str = Field("", description=DATE)
    prazo: str = Field("", description=DATE)
    prioridade: Prioridade = "normal"
    status: str = Field("", max_length=40, description="Ex.: Planejamento, Em andamento. Vazio = o primeiro")


class AtualizarProjeto(BaseModel):
    projeto: str = Field(..., min_length=1, max_length=200, description="Nome do projeto")
    status: str = Field("", max_length=40)
    prazo: str = Field("", description=DATE)
    inicio: str = Field("", description=DATE)
    prioridade: Prioridade | None = None
    cliente: str = Field("", max_length=120)
    descricao: str = Field("", max_length=1000)
    adicionar_responsavel: str = Field("", max_length=120)


class ListarProjetos(BaseModel):
    cliente: str = Field("", max_length=120)
    espaco: str = Field("", max_length=120)
    status: str = Field("", max_length=40)
    apenas_ativos: bool = True


def register(registry: ToolRegistry, org: OrgService) -> None:
    store = org.store
    mem = store.mem

    def actor(ctx: ToolContext) -> str:
        return "ai" if ctx.requested_by == "ai" else "user"

    def find_entity(name: str, types: tuple[str, ...]) -> dict | None:
        found = mem.find_by_alias(name, types) or mem.candidates(name, types, limit=1)
        return found[0] if found else None

    def ensure_entity(name: str, type_: str, ctx: ToolContext, created: list[str]) -> str:
        found = find_entity(name, (type_,) if type_ == "person" else ("organization", "person"))
        if found:
            return found["id"]
        node = mem.create_entity(type_, name, actor=actor(ctx))
        created.append(node["id"])
        return node["id"]

    def find_space(name: str) -> dict:
        same, similar = store.find_space(name)
        if same:
            return same
        if similar:
            return similar[0]
        raise ToolError(f"Não encontrei o espaço “{name}”.")

    def find_project(name: str) -> dict:
        p = store.find_project(name)
        if not p:
            raise ToolError(f"Não encontrei o projeto “{name}”. Se é um projeto novo, crie-o antes com "
                            "criar_projeto e repita esta chamada.")
        return p

    def stage_of(text: str) -> str:
        st = store.find_stage(text)
        if not st:
            raise ToolError(f"Status desconhecido: “{text}”. Opções: " + ", ".join(s["label"] for s in store.stages()))
        return st["id"]

    def done(reason: str) -> None:
        org.changed(reason)
        mem_changed = getattr(org.memory, "changed", None)
        if mem_changed:
            mem_changed(reason)

    async def delete_nodes(payload: dict) -> None:
        for nid in reversed(payload.get("nodes", [])):
            try:
                mem.delete_node(nid, actor="user")
            except NotFound:
                pass
        for cid in payload.get("contacts", []):
            store.remove_contact_point(cid, actor="user")
        if payload.get("entity_values"):
            store.update_contact_entity(payload["entity_id"], payload["entity_values"], actor="ai")
        if payload.get("project_values"):
            store.update_project(payload["project_id"], payload["project_values"], actor="ai")
        for eid in payload.get("edges", []):
            try:
                mem.delete_edge(eid, actor="user")
            except NotFound:
                pass
        for sid in payload.get("sectors", []):
            store.delete_sector(sid, actor="user")
        done("undo")

    # ------------------------------------------------------------------ cadastros
    async def criar_cadastro(ctx: ToolContext, a: CriarCadastro) -> ToolOutcome:
        type_ = TYPE_MAP[a.tipo]
        if mem.find_by_alias(a.nome, (type_,)):
            raise ToolError(f"“{a.nome}” já está cadastrado. Use atualizar_cadastro para mudar os dados.")
        contacts = [{"kind": k, "value": v} for k, v in (("phone", a.telefone), ("email", a.email),
                                                          ("address", a.endereco)) if v.strip()]
        try:
            e = store.create_contact_entity(type_, a.nome, summary=a.descricao, category=a.categoria,
                                            is_client=a.cliente, contacts=contacts, actor=actor(ctx))
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        done("created")
        return ToolOutcome({"id": e["id"], "nome": e["title"], "tipo": e["type_label"],
                            "contatos": [f"{c['kind_label']}: {c['value']}" for c in e["contacts"]]},
                           undo={"nodes": [e["id"]]})

    async def atualizar_cadastro(ctx: ToolContext, a: AtualizarCadastro) -> ToolOutcome:
        found = find_entity(a.nome, ("person", "organization"))
        if not found:
            raise ToolError(f"Não encontrei “{a.nome}” nos cadastros. Use criar_cadastro.")
        nid = found["id"]
        added, changes, before = [], {}, {}
        detail = store.contact_detail_basic(nid)
        for kind, value in (("phone", a.telefone), ("email", a.email), ("address", a.endereco), ("site", a.site)):
            if value.strip():
                cp = store.add_contact_point(nid, kind, value, actor=actor(ctx))
                if cp["new"]:
                    added.append(cp["id"])
        if a.categoria.strip():
            changes["category"] = a.categoria
        if a.descricao.strip():
            changes["summary"] = a.descricao
        if a.cliente is not None and found["type"] == "organization":
            changes["is_client"] = a.cliente
        if changes:
            before = {k: detail.get(k, "") for k in changes}
            try:
                store.update_contact_entity(nid, changes, actor=actor(ctx))
            except LockedError as exc:
                raise ToolError("Esse dado foi corrigido pelo usuário e não pode ser alterado pela IA.") from exc
        if not added and not changes:
            return ToolOutcome({"nome": found["title"], "alterado": False, "motivo": "nada novo"})
        done("updated")
        cur = store.contact_detail_basic(nid)
        return ToolOutcome({"nome": cur["title"], "alterado": True,
                            "contatos": [f"{c['kind_label']}: {c['value']}" + (" (principal)" if c["is_primary"]
                                                                               else "") for c in cur["contacts"]]},
                           undo={"contacts": added, "entity_id": nid, "entity_values": before})

    # ------------------------------------------------------------------ espaços
    async def criar_espaco(ctx: ToolContext, a: CriarEspaco) -> ToolOutcome:
        undo: dict = {"nodes": [], "sectors": []}
        sector_id = None
        if a.setor.strip():
            s = store.find_sector(a.setor)
            if s is None:
                s = store.create_sector(a.setor, actor=actor(ctx))
                undo["sectors"].append(s["id"])
            sector_id = s["id"]
        kind = SPACE_MAP[a.tipo]
        entity = None
        if kind in ("client", "company"):
            entity = find_entity(a.nome, ("organization",))
        elif kind == "project":
            entity = find_entity(a.nome, ("project",))
        try:
            sp = store.create_space(a.nome, sector_id=sector_id, kind=kind, description=a.descricao,
                                    entity_id=entity["id"] if entity else None, actor=actor(ctx),
                                    allow_similar=a.confirmado)
        except DuplicateError as exc:
            for sid in undo["sectors"]:
                store.delete_sector(sid, actor="user")
            if exc.similar:
                return ToolOutcome({"criado": False, "parecido": exc.existing["title"],
                                    "pergunta": f"Já existe o espaço “{exc.existing['title']}”. É o mesmo? Se for "
                                                "diferente, chame de novo com confirmado=true."})
            return ToolOutcome({"criado": False, "ja_existe": exc.existing["title"], "id": exc.existing["id"]})
        undo["nodes"].append(sp["id"])
        done("created")
        return ToolOutcome({"criado": True, "id": sp["id"], "espaco": sp["title"], "setor": sp["sector_name"],
                            "tipo": sp["kind_label"]}, undo=undo)

    async def adicionar_ao_espaco(ctx: ToolContext, a: AdicionarAoEspaco) -> ToolOutcome:
        sp = find_space(a.espaco)
        ent = find_entity(a.nome, ("person", "organization", "project"))
        if not ent:
            raise ToolError(f"Não encontrei “{a.nome}” nos cadastros.")
        edge = store.add_to_space(sp["id"], ent["id"], actor=actor(ctx))
        done("updated")
        return ToolOutcome({"espaco": sp["title"], "adicionado": ent["title"]},
                           undo={"edges": [edge["id"]] if edge.get("new") else []})

    # ------------------------------------------------------------------ projetos
    async def criar_projeto(ctx: ToolContext, a: CriarProjeto) -> ToolOutcome:
        if store.find_project(a.nome) and mem.find_by_alias(a.nome, ("project",)):
            raise ToolError(f"Já existe o projeto “{a.nome}”. Use atualizar_projeto.")
        created: list[str] = []
        client = ensure_entity(a.cliente, "organization", ctx, created) if a.cliente.strip() else None
        resp = [ensure_entity(n, "person", ctx, created) for n in a.responsaveis if n.strip()]
        space = (find_space(a.espaco)["id"] if a.espaco.strip()
                 else org.memory.space_of_conversation(ctx.conversation_id))
        try:
            p = store.create_project(a.nome, description=a.descricao, client_id=client, space_id=space,
                                     stage_id=stage_of(a.status) if a.status.strip() else None,
                                     priority=PRIO_MAP[a.prioridade], start_date=a.inicio or None,
                                     due_date=a.prazo or None, responsible_ids=resp, actor=actor(ctx))
        except ValueError as exc:
            for nid in created:
                mem.delete_node(nid, actor="user")
            raise ToolError(str(exc)) from exc
        done("created")
        return ToolOutcome({"id": p["id"], "projeto": p["title"], "status": p["stage_label"], "prazo": p["due_date"],
                            "cliente": p["client_title"], "espaco": p["space_title"],
                            "responsaveis": [r["title"] for r in p["responsibles"]]},
                           undo={"nodes": [*created, p["id"]]})

    async def atualizar_projeto(ctx: ToolContext, a: AtualizarProjeto) -> ToolOutcome:
        p = find_project(a.projeto)
        values: dict = {}
        created: list[str] = []
        if a.status.strip():
            values["stage_id"] = stage_of(a.status)
        if a.prazo.strip():
            values["due_date"] = a.prazo
        if a.inicio.strip():
            values["start_date"] = a.inicio
        if a.prioridade:
            values["priority"] = PRIO_MAP[a.prioridade]
        if a.descricao.strip():
            values["description"] = a.descricao
        if a.cliente.strip():
            values["client_id"] = ensure_entity(a.cliente, "organization", ctx, created)
        if a.adicionar_responsavel.strip():
            rid = ensure_entity(a.adicionar_responsavel, "person", ctx, created)
            values["responsible_ids"] = [r["id"] for r in p["responsibles"]] + [rid]
        if not values:
            return ToolOutcome({"projeto": p["title"], "alterado": False})
        keymap = {"stage_id": "stage_id", "due_date": "due_date", "start_date": "start_date", "priority": "priority",
                  "description": "description", "client_id": "client_id"}
        before = {k: (p[keymap[k]] if k != "client_id" else p["client_id"]) or None for k in values
                  if k in keymap}
        if "responsible_ids" in values:
            before["responsible_ids"] = [r["id"] for r in p["responsibles"]]
        try:
            new = store.update_project(p["id"], values, actor=actor(ctx))
        except (ValueError, LockedError) as exc:
            raise ToolError(str(exc) or "Não foi possível alterar o projeto.") from exc
        done("updated")
        return ToolOutcome({"projeto": new["title"], "status": new["stage_label"], "prazo": new["due_date"],
                            "prioridade": new["priority_label"], "cliente": new["client_title"],
                            "responsaveis": [r["title"] for r in new["responsibles"]]},
                           undo={"project_id": p["id"], "project_values": before, "nodes": created})

    async def listar_projetos(ctx: ToolContext, a: ListarProjetos) -> ToolOutcome:
        client = find_entity(a.cliente, ("organization", "person")) if a.cliente.strip() else None
        if a.cliente.strip() and not client:
            raise ToolError(f"Não encontrei o cliente “{a.cliente}”.")
        space = find_space(a.espaco)["id"] if a.espaco.strip() else None
        if space is None and not a.cliente.strip():
            scope = org.scope_for(ctx.conversation_id, "")
            space = scope.space_id if scope else None
        rows = store.projects(client_id=client["id"] if client else None, space_id=space,
                              stage_ids=[stage_of(a.status)] if a.status.strip() else None,
                              include_done=not a.apenas_ativos)
        return ToolOutcome({"total": len(rows), "projetos": [
            {"nome": p["title"], "status": p["stage_label"], "prazo": p["due_date"], "atrasado": p["overdue"],
             "prioridade": p["priority_label"], "cliente": p["client_title"],
             "responsaveis": [r["title"] for r in p["responsibles"]]} for p in rows[:40]]})

    reg = registry.register
    reg(ToolSpec("criar_cadastro", "Cadastra uma pessoa ou empresa nova, com contatos.", CriarCadastro,
                 "atualizar_cadastros", "write", criar_cadastro, lambda a: f"Cadastrar {a.tipo} “{a.nome}”",
                 undo=delete_nodes))
    reg(ToolSpec("atualizar_cadastro", "Atualiza o cadastro de uma pessoa ou empresa: novo telefone, e-mail, "
                 "endereço, site, categoria ou descrição. Ex.: 'adicione o novo telefone do Deivis'.",
                 AtualizarCadastro, "atualizar_cadastros", "write", atualizar_cadastro,
                 lambda a: f"Atualizar cadastro de “{a.nome}”", undo=delete_nodes))
    reg(ToolSpec("criar_espaco", "Cria um espaço (de um cliente, empresa, projeto ou assunto) dentro de um setor. "
                 "Não cria duplicado; se houver um parecido, pergunte ao usuário.", CriarEspaco,
                 "atualizar_cadastros", "write", criar_espaco, lambda a: f"Criar espaço “{a.nome}”",
                 undo=delete_nodes))
    reg(ToolSpec("adicionar_ao_espaco", "Coloca uma pessoa, empresa ou projeto dentro de um espaço.",
                 AdicionarAoEspaco, "atualizar_cadastros", "write", adicionar_ao_espaco,
                 lambda a: f"Adicionar “{a.nome}” ao espaço “{a.espaco}”", undo=delete_nodes))
    reg(ToolSpec("criar_projeto", "Cria um projeto com cliente, responsáveis, datas, prioridade e status.",
                 CriarProjeto, "organizar_projetos", "write", criar_projeto, lambda a: f"Criar projeto “{a.nome}”",
                 undo=delete_nodes))
    reg(ToolSpec("atualizar_projeto", "Muda status, prazo, prioridade, cliente, descrição ou responsáveis de um "
                 "projeto.", AtualizarProjeto, "organizar_projetos", "write", atualizar_projeto,
                 lambda a: f"Atualizar projeto “{a.projeto}”", undo=delete_nodes))
    reg(ToolSpec("listar_projetos", "Lista projetos, com filtros por cliente, espaço e status.", ListarProjetos,
                 "consultar_memoria", "read", listar_projetos, lambda a: "Listar projetos"))
