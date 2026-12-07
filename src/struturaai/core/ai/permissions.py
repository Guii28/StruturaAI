"""Central de permissões.

Cada ferramenta pertence a uma categoria; cada categoria tem um modo: permitido, exigir
confirmação ou bloqueado. A verificação acontece no Core, fora do modelo: a IA não tem como
contorná-la. Ações pedidas pela IA nunca são confirmadas por inferência; só pelo clique do usuário.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Literal

from struturaai.core.db.connection import transaction
from struturaai.shared.timeutil import utc_now_iso

Mode = Literal["allow", "confirm", "block"]
MODES: tuple[str, ...] = ("allow", "confirm", "block")


@dataclass(frozen=True)
class Category:
    code: str
    label: str
    description: str
    default: Mode
    group: str  # "internal" ou "external"


CATEGORIES: tuple[Category, ...] = (
    Category("consultar_memoria", "Consultar memória e histórico",
             "Buscar em conversas, memórias e registros já salvos.", "allow", "internal"),
    Category("consultar_sistema", "Consultar o StruturaAI",
             "Ver modelos, configurações e o estado do aplicativo.", "allow", "internal"),
    Category("organizar_conversas", "Organizar conversas", "Renomear e fixar conversas.", "allow", "internal"),
    Category("salvar_memoria", "Salvar memórias", "Registrar fatos, preferências e decisões.", "allow", "internal"),
    Category("criar_anotacoes", "Criar anotações", "Registrar anotações e ideias.", "allow", "internal"),
    Category("atualizar_cadastros", "Atualizar cadastros",
             "Criar e alterar pessoas, empresas, setores e espaços.", "allow", "internal"),
    Category("organizar_projetos", "Organizar projetos", "Criar e alterar projetos.", "allow", "internal"),
    Category("criar_tarefa", "Criar tarefas", "Criar tarefas e subtarefas.", "allow", "internal"),
    Category("alterar_tarefa", "Alterar tarefas", "Editar, concluir e reorganizar tarefas.", "allow", "internal"),
    Category("criar_compromisso", "Criar compromissos", "Criar eventos na agenda.", "allow", "internal"),
    Category("atualizar_calendario", "Atualizar calendário", "Alterar eventos existentes.", "allow", "internal"),
    Category("gerenciar_conteudos", "Gerenciar conteúdos",
             "Criar e mover conteúdos no fluxo de produção.", "allow", "internal"),
    Category("pesquisar_documentos", "Pesquisar documentos",
             "Buscar nos documentos das pastas autorizadas.", "allow", "internal"),
    Category("excluir_dados", "Excluir informações",
             "Excluir conversas, memórias, tarefas, cadastros e outros registros.", "confirm", "internal"),
    Category("abrir_arquivos", "Abrir arquivos", "Abrir arquivos das pastas autorizadas.", "confirm", "external"),
    Category("abrir_programas", "Abrir programas", "Abrir programas instalados no Windows.", "confirm", "external"),
    Category("criar_documentos", "Criar documentos e pastas",
             "Criar arquivos e pastas dentro das pastas autorizadas.", "confirm", "external"),
    Category("organizar_arquivos", "Mover e renomear arquivos",
             "Mover e renomear arquivos dentro das pastas autorizadas.", "confirm", "external"),
    Category("pesquisar_internet", "Pesquisar na internet",
             "Enviar uma consulta para o serviço de pesquisa configurado.", "confirm", "external"),
    Category("comandos_windows", "Executar comandos no Windows",
             "Executar comandos do sistema. Bloqueado por padrão.", "block", "external"),
)
BY_CODE = {c.code: c for c in CATEGORIES}


class PermissionService:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def mode(self, category: str) -> Mode:
        cat = BY_CODE.get(category)
        if cat is None:
            return "block"  # categoria desconhecida nunca é liberada
        row = self._conn.execute("SELECT mode FROM permission_policy WHERE category=?", (category,)).fetchone()
        return row["mode"] if row else cat.default

    def set_mode(self, category: str, mode: str) -> None:
        if category not in BY_CODE:
            raise KeyError(category)
        if mode not in MODES:
            raise ValueError("modo inválido")
        with transaction(self._conn):
            self._conn.execute(
                "INSERT INTO permission_policy(category, mode, updated_at) VALUES (?,?,?) "
                "ON CONFLICT(category) DO UPDATE SET mode=excluded.mode, updated_at=excluded.updated_at",
                (category, mode, utc_now_iso()))

    def reset(self) -> None:
        with transaction(self._conn):
            self._conn.execute("DELETE FROM permission_policy")

    def describe(self, available: set[str]) -> list[dict]:
        """Categorias com o modo atual. `available` = categorias que já têm ferramentas."""
        return [{"code": c.code, "label": c.label, "description": c.description, "group": c.group,
                 "default": c.default, "mode": self.mode(c.code), "available": c.code in available}
                for c in CATEGORIES]
