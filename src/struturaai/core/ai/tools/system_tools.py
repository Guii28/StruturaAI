"""Ferramentas de consulta ao próprio StruturaAI (modelos e funções configuradas)."""

from __future__ import annotations

from pydantic import BaseModel

from struturaai.core.ai.tools.base import ToolContext, ToolOutcome, ToolRegistry, ToolSpec


class SemArgumentos(BaseModel):
    pass


def register(registry: ToolRegistry, ai, ollama) -> None:
    async def consultar(ctx: ToolContext, a: SemArgumentos) -> ToolOutcome:
        return ToolOutcome({
            "ollama": ollama.status()["state"],
            "modelos_instalados": [m["name"] for m in ollama.models],
            "modelos_carregados": [m["name"] for m in ollama.running],
            "funcoes": [{"funcao": f["label"], "modelo": f["status"]["model"], "estado": f["status"]["state"]}
                        for f in ai.describe()],
        })

    registry.register(ToolSpec(
        "consultar_modelos", "Informa os modelos instalados no Ollama e qual modelo atende cada função da IA.",
        SemArgumentos, "consultar_sistema", "read", consultar, lambda a: "Consultar modelos e funções"))
