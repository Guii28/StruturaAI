"""Comandos rápidos da janela flutuante (começam com "/").

Cada comando só aciona o que já existe: uma tela do painel ou uma mensagem enviada pela
mesma API do chat. Pedidos em linguagem natural não passam por aqui; vão direto ao chat.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class Command:
    name: str
    hint: str                 # o que escrever depois ("" = comando sem argumento)
    description: str
    prompt: str = ""          # mensagem enviada ao chat; {arg} é substituído


COMMANDS: tuple[Command, ...] = (
    Command("anotar", "o que anotar", "Guardar na memória", "Anote na memória: {arg}"),
    Command("pendencias", "", "Pendências de hoje", "Quais são minhas pendências de hoje?"),
    Command("entrega", "", "Próxima entrega", "Qual é a próxima entrega?"),
    Command("ideia", "a ideia", "Guardar uma ideia", "Adicione uma ideia na memória: {arg}"),
    Command("buscar", "o que procurar", "Buscar na memória"),
    Command("abrir", "tela", "Abrir uma tela do painel"),
    Command("nova", "", "Nova conversa"),
    Command("config", "", "Configurações"),
)

# nome digitado -> índice da seção em Main.qml
SECTIONS = {
    "visao geral": 0, "inicio": 0, "assistente": 1, "conversa": 1, "memoria": 2, "setores": 3,
    "pessoas": 4, "empresas": 4, "projetos": 5, "tarefas": 6, "conteudo": 7, "calendario": 8,
    "agenda": 8, "documentos": 9, "configuracoes": 10,
}
MEMORY_SECTION = 2
SETTINGS_SECTION = 10


def fold(text: str) -> str:
    t = unicodedata.normalize("NFKD", text.strip().lower())
    return "".join(c for c in t if not unicodedata.combining(c))


@dataclass(frozen=True)
class Action:
    kind: str                 # send | new | open | search | error
    value: str = ""
    section: int = -1


def resolve(text: str) -> Action:
    """Interpreta o texto digitado. Texto que não começa com "/" é enviado como está."""
    text = text.strip()
    if not text.startswith("/"):
        return Action("send", text)
    name, _, arg = text[1:].partition(" ")
    name, arg = fold(name), arg.strip()
    command = next((c for c in COMMANDS if c.name == name), None)
    if command is None:
        return Action("error", f"Comando desconhecido: /{name}")
    if command.hint and not arg:
        return Action("error", f"Complete o comando: /{command.name} {command.hint}")
    if command.name == "nova":
        return Action("new")
    if command.name == "config":
        return Action("open", section=SETTINGS_SECTION)
    if command.name == "buscar":
        return Action("search", arg, MEMORY_SECTION)
    if command.name == "abrir":
        section = SECTIONS.get(fold(arg))
        if section is None:
            return Action("error", f"Não conheço a tela “{arg}”")
        return Action("open", section=section)
    return Action("send", command.prompt.format(arg=arg))


def suggestions(text: str) -> list[dict[str, str]]:
    """Comandos que combinam com o que está sendo digitado depois de "/"."""
    if not text.startswith("/") or " " in text:
        return []
    prefix = fold(text[1:])
    return [{"name": c.name, "hint": c.hint, "description": c.description}
            for c in COMMANDS if c.name.startswith(prefix)]
