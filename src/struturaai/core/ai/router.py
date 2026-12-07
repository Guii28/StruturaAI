"""Roteamento de solicitações: escolhe a função da IA pela intenção da mensagem.

1. Regras determinísticas: escolha manual do usuário, roteamento automático desligado e
   cumprimentos curtos (não precisam de modelo).
2. Classificação pelo modelo da função "Organização", com saída estruturada (JSON Schema)
   validada. O modelo recebe a última troca da conversa para entender pedidos como
   "agora deixa mais formal".
3. Qualquer falha, demora ou confiança baixa → Assistente principal.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
import unicodedata
from dataclasses import asdict, dataclass
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from struturaai.core.ai.functions import CODES, DEFAULT_FUNCTION, FUNCTIONS
from struturaai.core.ai.ollama.client import OllamaError
from struturaai.core.services.ai_manager import AiManager, NoModelError

log = logging.getLogger(__name__)

ROUTER_TIMEOUT_S = 60.0
_GREETINGS = {"oi", "ola", "opa", "e ai", "eai", "bom dia", "boa tarde", "boa noite", "obrigado", "obrigada",
              "valeu", "ok", "okay", "certo", "beleza", "tudo bem", "tudo bom", "oi tudo bem", "ola tudo bem",
              "muito obrigado", "muito obrigada", "tchau", "ate mais", "blz", "show", "perfeito"}


@dataclass
class RouteDecision:
    function: str
    routed_by: str              # manual | rule | auto | fallback
    intent: str = ""
    confidence: float | None = None
    reason: str = ""
    duration_ms: int = 0
    router_model: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class _Classification(BaseModel):
    funcao: str
    intencao: str = Field("", max_length=300)
    confianca: float = Field(0.0, ge=0.0, le=1.0)


SCHEMA = {
    "type": "object",
    "properties": {
        "funcao": {"type": "string", "enum": list(CODES)},
        "intencao": {"type": "string"},
        "confianca": {"type": "number"},
    },
    "required": ["funcao", "intencao", "confianca"],
}


def _system_prompt() -> str:
    lines = [
        "Você é o roteador do StruturaAI, um assistente pessoal. Escolha qual função deve atender a "
        "mensagem do usuário, considerando a INTENÇÃO do pedido e não palavras isoladas.",
        "",
        "Funções disponíveis:",
    ]
    lines += [f"- {f.code}: {f.route_hint}" for f in FUNCTIONS]
    lines += [
        "",
        "Exemplos de raciocínio:",
        "- 'Escreva uma proposta para o cliente' → writing (o pedido é produzir texto).",
        "- 'O que eu combinei com o Deivis?' → memory (recuperar algo já dito).",
        "- 'Lembre-me de ligar amanhã' → organization (criar um registro).",
        "- 'Esse orçamento compensa?' → analysis.",
        "- 'Resuma nossa conversa' → summaries.",
        "- 'Quais as novidades sobre carros elétricos?' → research.",
        "",
        'Responda somente com JSON: {"funcao": "<código>", "intencao": "<frase curta>", '
        '"confianca": <0 a 1>}.',
    ]
    return "\n".join(lines)


def _normalize(text: str) -> str:
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^\w\s]", " ", t)
    return " ".join(t.split())


def is_small_talk(text: str) -> bool:
    return _normalize(text) in _GREETINGS


class Router:
    def __init__(self, ai: AiManager, settings) -> None:
        self._ai = ai
        self._settings = settings
        self._system = _system_prompt()

    async def route(self, text: str, *, manual: str | None = None,
                    recent: list[dict[str, Any]] | None = None) -> RouteDecision:
        if manual:
            if manual not in CODES:
                raise KeyError(manual)
            return RouteDecision(manual, "manual", reason="Escolhida por você")
        cfg = self._settings.get_all()
        if not cfg["ai.auto_routing"]:
            return RouteDecision(DEFAULT_FUNCTION, "rule", reason="Roteamento automático desligado")
        if is_small_talk(text):
            return RouteDecision(DEFAULT_FUNCTION, "rule", intent="cumprimento", confidence=1.0,
                                 reason="Mensagem curta de conversa")
        try:
            r = self._ai.resolve("organization")
        except NoModelError as exc:
            return RouteDecision(DEFAULT_FUNCTION, "fallback", reason=str(exc))

        user = f"Mensagem: {text[:2000]}"
        if recent:
            ctx = "\n".join(f"{m['role']}: {m['content'][:300]}" for m in recent[-2:] if m["content"].strip())
            if ctx:
                user = f"Contexto (última troca da conversa):\n{ctx}\n\n{user}"
        started = time.monotonic()
        try:
            out = await asyncio.wait_for(self._ai_chat(r, user), ROUTER_TIMEOUT_S)
            parsed = _Classification.model_validate_json(_extract_json(out["content"]))
        except TimeoutError:
            return self._fail("O roteador demorou demais", started, r.model)
        except (OllamaError, ValidationError, ValueError) as exc:
            log.info("roteador falhou: %s", type(exc).__name__)
            return self._fail("O roteador não conseguiu classificar a mensagem", started, r.model)
        ms = int((time.monotonic() - started) * 1000)
        if parsed.funcao not in CODES:
            return self._fail("Função desconhecida devolvida pelo roteador", started, r.model)
        if parsed.confianca < cfg["ai.router_min_confidence"]:
            return RouteDecision(DEFAULT_FUNCTION, "auto", parsed.intencao, parsed.confianca,
                                 f"Confiança baixa para '{parsed.funcao}'", ms, r.model)
        return RouteDecision(parsed.funcao, "auto", parsed.intencao, parsed.confianca, "", ms, r.model)

    async def _ai_chat(self, r, user: str) -> dict[str, Any]:
        return await self._ai_client().chat(
            r.model, [{"role": "system", "content": self._system}, {"role": "user", "content": user}],
            format=SCHEMA, think=False if r.thinks else None,
            options={"temperature": 0, "num_ctx": 4096, "num_predict": 200}, keep_alive=r.keep_alive,
            timeout=ROUTER_TIMEOUT_S)

    def _ai_client(self):
        return self._ai._ollama.client  # noqa: SLF001 - o cliente atual (muda se o endereço mudar)

    @staticmethod
    def _fail(reason: str, started: float, model: str) -> RouteDecision:
        return RouteDecision(DEFAULT_FUNCTION, "fallback", reason=reason,
                             duration_ms=int((time.monotonic() - started) * 1000), router_model=model)


def _extract_json(text: str) -> str:
    """Aceita JSON puro ou cercado por texto/```json (alguns modelos ignoram o formato)."""
    text = text.strip()
    if text.startswith("{"):
        return text
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("sem JSON")
    return m.group(0)
