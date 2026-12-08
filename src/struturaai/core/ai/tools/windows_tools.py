"""Ferramentas de ação no Windows: abrir arquivos, sites e programas; criar pasta; mover e renomear.

Regras:
- Arquivos só dentro das pastas autorizadas (caminhos resolvidos; links e junções que escapam são recusados).
- Nada de executáveis, scripts ou atalhos em "abrir arquivo"; programas só pelo Menu Iniciar e uma lista curta.
- Nenhuma ferramenta executa comando de shell (a categoria comandos_windows continua bloqueada).
- Nunca sobrescreve: se o destino existe, a ação falha. Criar pasta, mover e renomear podem ser desfeitos.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, Field

from struturaai.core.ai.tools.base import ToolContext, ToolError, ToolOutcome, ToolRegistry, ToolSpec
from struturaai.core.windows import programs
from struturaai.core.windows.guard import (
    RootsProvider,
    check_name,
    check_not_executable,
    is_link,
    resolve_inside,
)
from struturaai.core.windows.launcher import Launcher


class AbrirArquivo(BaseModel):
    caminho: str = Field(..., min_length=1, max_length=500,
                         description="Caminho completo de um arquivo ou pasta dentro das pastas autorizadas")


class AbrirSite(BaseModel):
    url: str = Field(..., min_length=1, max_length=2000, description="Endereço http:// ou https://")


class AbrirPrograma(BaseModel):
    nome: str = Field(..., min_length=1, max_length=80, description="Nome do programa instalado (ex.: Word, Chrome)")


class CriarPasta(BaseModel):
    caminho: str = Field(..., min_length=1, max_length=500,
                         description="Caminho completo da nova pasta, dentro de uma pasta autorizada")


class MoverArquivo(BaseModel):
    origem: str = Field(..., min_length=1, max_length=500, description="Caminho completo do arquivo ou pasta")
    destino_pasta: str = Field(..., min_length=1, max_length=500,
                               description="Pasta de destino, que já existe, dentro de uma pasta autorizada")


class RenomearArquivo(BaseModel):
    caminho: str = Field(..., min_length=1, max_length=500, description="Caminho completo do arquivo ou pasta")
    novo_nome: str = Field(..., min_length=1, max_length=150, description="Só o novo nome, sem pasta")


def _same_path(a: str | Path, b: str | Path) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def register(registry: ToolRegistry, roots: RootsProvider, launcher: Launcher | None = None) -> None:
    """`roots` devolve os caminhos das pastas autorizadas no momento da chamada."""
    launch = launcher or Launcher()

    def inside(raw: str, **kw) -> Path:
        return resolve_inside(raw, roots, **kw)

    # ------------------------------------------------------------------ abrir
    async def h_abrir_arquivo(ctx: ToolContext, a: AbrirArquivo) -> ToolOutcome:
        p = inside(a.caminho)
        if p.is_file():
            check_not_executable(p, "Abrir esse tipo de arquivo")
        elif not p.is_dir():
            raise ToolError("Só é possível abrir arquivos e pastas.")
        try:
            launch.startfile(str(p))
        except OSError as exc:
            raise ToolError("O Windows não conseguiu abrir isso.") from exc
        return ToolOutcome({"aberto": str(p)})

    async def h_abrir_site(ctx: ToolContext, a: AbrirSite) -> ToolOutcome:
        url = a.url.strip()
        parts = urlsplit(url)
        if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
            raise ToolError("Só é possível abrir endereços http:// ou https://.")
        if parts.username or parts.password or any(c in url for c in "\r\n\t "):
            raise ToolError("Endereço inválido.")
        if not launch.open_url(url):
            raise ToolError("O navegador padrão não pôde ser aberto.")
        return ToolOutcome({"aberto": url})

    async def h_abrir_programa(ctx: ToolContext, a: AbrirPrograma) -> ToolOutcome:
        found, candidates = programs.resolve(a.nome)
        if found is None:
            if not candidates:
                raise ToolError(f"Não encontrei nenhum programa parecido com “{a.nome}”.")
            nomes = [c.name for c in candidates]
            return ToolOutcome({"aberto": False, "pergunta": "Qual destes programas você quer abrir?",
                                "candidatos": nomes})
        try:
            launch.startfile(found.target)
        except OSError as exc:
            raise ToolError(f"O Windows não conseguiu abrir {found.name}.") from exc
        return ToolOutcome({"aberto": True, "programa": found.name})

    # ------------------------------------------------------------------ pasta, mover, renomear
    async def h_criar_pasta(ctx: ToolContext, a: CriarPasta) -> ToolOutcome:
        target = inside(a.caminho, must_exist=False, allow_root=False)
        check_name(target.name)
        if os.path.lexists(target):
            raise ToolError("Já existe um arquivo ou pasta com esse nome.")
        if not target.parent.is_dir():
            raise ToolError("A pasta onde ela seria criada não existe.")
        inside(str(target.parent))
        os.mkdir(target)
        return ToolOutcome({"criada": str(target)}, undo={"pasta": str(target)})

    async def u_criar_pasta(p: dict) -> None:
        folder = inside(p["pasta"], allow_root=False)
        if not folder.is_dir():
            raise ToolError("A pasta já não existe.")
        if any(folder.iterdir()):
            raise ToolError("A pasta não está mais vazia; não vou apagá-la.")
        os.rmdir(folder)

    def _check_source(raw: str) -> None:
        if is_link(Path(raw.strip().strip('"'))):
            raise ToolError("Atalhos simbólicos e junções não podem ser movidos.")

    async def h_mover(ctx: ToolContext, a: MoverArquivo) -> ToolOutcome:
        src = inside(a.origem, allow_root=False)
        _check_source(a.origem)
        dest_dir = inside(a.destino_pasta)
        if not dest_dir.is_dir():
            raise ToolError("A pasta de destino não existe.")
        if src.is_dir() and (_same_path(dest_dir, src) or str(dest_dir).lower().startswith(str(src).lower() + os.sep)):
            raise ToolError("Não dá para mover uma pasta para dentro dela mesma.")
        target = dest_dir / src.name
        if os.path.lexists(target):
            raise ToolError("Já existe um item com esse nome na pasta de destino; nada foi movido.")
        shutil.move(str(src), str(target))
        return ToolOutcome({"de": str(src), "para": str(target)}, undo={"origem": str(src), "destino": str(target)})

    async def h_renomear(ctx: ToolContext, a: RenomearArquivo) -> ToolOutcome:
        src = inside(a.caminho, allow_root=False)
        _check_source(a.caminho)
        name = check_name(a.novo_nome)
        if src.is_file() and Path(name).suffix.lower() != src.suffix.lower():
            check_not_executable(name, "Esse novo tipo de arquivo")
        target = src.with_name(name)
        if name == src.name:
            raise ToolError("O novo nome é igual ao atual.")
        if os.path.lexists(target) and not (name.lower() == src.name.lower() and _same_path(target, src)):
            raise ToolError("Já existe um item com esse nome; nada foi renomeado.")
        os.rename(src, target)
        return ToolOutcome({"de": str(src), "para": str(target)}, undo={"origem": str(src), "destino": str(target)})

    async def u_mover(p: dict) -> None:
        dest = inside(p["destino"], allow_root=False)
        inside(p["origem"], must_exist=False, allow_root=False)
        # mantém a grafia original do nome (o Windows normaliza maiúsculas de nomes que já existem)
        origin = inside(str(Path(p["origem"]).parent)) / Path(p["origem"]).name
        if not os.path.lexists(dest):
            raise ToolError("O item já não está onde foi deixado.")
        if os.path.lexists(origin) and not _same_path(origin, dest):
            raise ToolError("O lugar de origem já foi ocupado por outro item.")
        if not origin.parent.is_dir():
            raise ToolError("A pasta de origem já não existe.")
        shutil.move(str(dest), str(origin))

    # ------------------------------------------------------------------ registro
    def add(name, desc, model, category, effect, handler, describe, undo=None):
        registry.register(ToolSpec(name=name, description=desc, params=model, category=category, effect=effect,
                                   handler=handler, describe=describe, undo=undo))

    add("abrir_arquivo", "Abre um arquivo ou pasta das pastas autorizadas no programa padrão do Windows. "
        "Não abre executáveis, scripts nem atalhos.", AbrirArquivo, "abrir_arquivos", "external",
        h_abrir_arquivo, lambda a: f"Abrir {Path(a.caminho).name or a.caminho}")
    add("abrir_site", "Abre um endereço http ou https no navegador padrão.", AbrirSite, "abrir_programas",
        "external", h_abrir_site, lambda a: f"Abrir o site {urlsplit(a.url).hostname or a.url}")
    add("abrir_programa", "Abre um programa instalado pelo nome (ex.: Word, Chrome, Bloco de Notas). Se houver "
        "mais de um parecido, devolve as opções para perguntar ao usuário.", AbrirPrograma, "abrir_programas",
        "external", h_abrir_programa, lambda a: f"Abrir o programa {a.nome}")
    add("criar_pasta", "Cria uma pasta dentro de uma pasta autorizada.", CriarPasta, "criar_documentos", "write",
        h_criar_pasta, lambda a: f"Criar a pasta {Path(a.caminho).name or a.caminho}", undo=u_criar_pasta)
    add("mover_arquivo", "Move um arquivo ou pasta para outra pasta autorizada, sem sobrescrever nada.",
        MoverArquivo, "organizar_arquivos", "write", h_mover,
        lambda a: f"Mover {Path(a.origem).name} para {Path(a.destino_pasta).name or a.destino_pasta}", undo=u_mover)
    add("renomear_arquivo", "Renomeia um arquivo ou pasta dentro das pastas autorizadas, sem sobrescrever nada.",
        RenomearArquivo, "organizar_arquivos", "write", h_renomear,
        lambda a: f"Renomear {Path(a.caminho).name} para {a.novo_nome}", undo=u_mover)
