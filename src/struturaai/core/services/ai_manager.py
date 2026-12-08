"""Gerenciador de Inteligência: resolve qual modelo e quais parâmetros cada função usa.

Ordem de escolha do modelo de uma função:
  escolha manual na conversa → modelo do perfil (ou o modelo padrão geral) → reserva do perfil
  → reserva geral. O primeiro instalado e capaz de conversar é usado; os seguintes ficam como
  reserva para falhas durante a resposta (ex.: modelo que não cabe na memória).
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from struturaai.core.ai.functions import BY_CODE, FUNCTIONS
from struturaai.core.ai.ollama.client import OllamaError
from struturaai.core.repositories.ai_profiles import AiProfileRepository
from struturaai.core.repositories.settings import SettingsRepository
from struturaai.core.services.ollama_service import OllamaService

log = logging.getLogger(__name__)


class NoModelError(Exception):
    """Nenhum modelo utilizável para a função."""


@dataclass
class Resolved:
    function: str
    model: str
    options: dict[str, Any]
    instructions: str
    keep_alive: str
    is_fallback: bool = False
    fallback_reason: str = ""
    reserves: list[str] = field(default_factory=list)   # próximos modelos se este falhar
    capabilities: list[str] = field(default_factory=list)
    context_length: int | None = None   # máximo que o modelo aceita (do Ollama); None = desconhecido

    @property
    def supports_tools(self) -> bool:
        return "tools" in self.capabilities

    @property
    def thinks(self) -> bool:
        return "thinking" in self.capabilities


class AiManager:
    def __init__(self, profiles: AiProfileRepository, settings: SettingsRepository,
                 ollama: OllamaService) -> None:
        self.profiles = profiles
        self._settings = settings
        self._ollama = ollama

    # ------------------------------------------------------------------ resolução
    def chain(self, function: str, override: str | None = None,
              cfg: dict[str, Any] | None = None) -> list[str]:
        cfg = cfg or self._settings.get_all()
        prof = self.profiles.get(function)
        primary = override or prof["model"] or cfg["ollama.default_model"]
        out: list[str] = []
        for m in (primary, prof["fallback_model"], cfg["ai.fallback_model"]):
            if m and m not in out:
                out.append(m)
        return out

    def usable(self, model: str) -> bool:
        return self._ollama.has_model(model) and self._ollama.can_chat(model)

    def capabilities(self, model: str) -> list[str]:
        for m in self._ollama.models:
            if m["name"] == model:
                return list(m.get("capabilities") or [])
        return []

    def context_length(self, model: str) -> int | None:
        for m in self._ollama.models:
            if m["name"] == model:
                return m.get("context_length") or None
        return None

    def resolve(self, function: str, override: str | None = None) -> Resolved:
        if function not in BY_CODE:
            raise KeyError(function)
        cfg = self._settings.get_all()
        chain = self.chain(function, override, cfg)
        if not chain:
            raise NoModelError("Nenhum modelo escolhido. Defina um modelo padrão em Configurações.")
        usable = [m for m in chain if self.usable(m)]
        if not usable:
            raise NoModelError(f"O modelo '{chain[0]}' não está disponível no Ollama e não há reserva instalada.")
        model = usable[0]
        prof = self.profiles.get(function)
        fn = BY_CODE[function]
        temperature = prof["temperature"] if prof["temperature"] is not None else (
            fn.temperature if function != "assistant" else cfg["ollama.temperature"])
        max_ctx = self.context_length(model)
        num_ctx = prof["num_ctx"] or cfg["ollama.num_ctx"]
        options = {
            "temperature": temperature,
            "top_p": prof["top_p"] if prof["top_p"] is not None else cfg["ollama.top_p"],
            "num_ctx": min(num_ctx, max_ctx) if max_ctx else num_ctx,
        }
        instructions = prof["instructions"] if prof["instructions"] is not None else fn.instructions
        reason = ""
        if model != chain[0]:
            reason = f"O modelo '{chain[0]}' não está disponível; usando a reserva '{model}'."
        return Resolved(function, model, options, instructions or "", f"{cfg['ollama.keep_alive_minutes']}m",
                        is_fallback=model != chain[0], fallback_reason=reason,
                        reserves=usable[1:], capabilities=self.capabilities(model), context_length=max_ctx)

    def status(self, function: str) -> dict[str, Any]:
        chain = self.chain(function)
        if self._ollama.state != "connected":
            return {"state": "disconnected", "model": chain[0] if chain else "",
                    "message": "Ollama desconectado"}
        try:
            r = self.resolve(function)
        except NoModelError as exc:
            return {"state": "unavailable", "model": chain[0] if chain else "", "message": str(exc)}
        if r.is_fallback:
            return {"state": "fallback", "model": r.model, "message": r.fallback_reason}
        return {"state": "ok", "model": r.model, "message": "Pronto"}

    # ------------------------------------------------------------------ visão para a interface
    def describe(self) -> list[dict[str, Any]]:
        cfg = self._settings.get_all()
        out = []
        for fn in FUNCTIONS:
            prof = self.profiles.get(fn.code)
            out.append({
                "function": fn.code, "label": fn.label, "description": fn.description,
                "profile": prof,
                "defaults": {
                    "model": cfg["ollama.default_model"],
                    "temperature": fn.temperature if fn.code != "assistant" else cfg["ollama.temperature"],
                    "top_p": cfg["ollama.top_p"], "num_ctx": cfg["ollama.num_ctx"],
                    "instructions": fn.instructions,
                },
                "status": self.status(fn.code),
            })
        return out

    # ------------------------------------------------------------------ teste de funcionamento
    async def test(self, function: str) -> dict[str, Any]:
        try:
            r = self.resolve(function)
        except NoModelError as exc:
            self.profiles.record_test(function, False, str(exc))
            return {"ok": False, "detail": str(exc)}
        messages = []
        if r.instructions:
            messages.append({"role": "system", "content": r.instructions})
        messages.append({"role": "user", "content": "Teste de funcionamento. Responda apenas com a palavra OK."})
        started = time.monotonic()
        try:
            out = await self._ollama.client.chat(
                r.model, messages, options={**r.options, "num_predict": 64},
                think=False if r.thinks else None, keep_alive=r.keep_alive, timeout=180)
        except OllamaError as exc:
            detail = f"{r.model}: {exc}"
            self.profiles.record_test(function, False, detail)
            return {"ok": False, "detail": detail}
        ms = int((time.monotonic() - started) * 1000)
        ok = bool(out["content"].strip())
        detail = (f"{r.model} respondeu em {ms / 1000:.1f} s" if ok else f"{r.model} não devolveu texto")
        if r.is_fallback:
            detail += " (reserva)"
        self.profiles.record_test(function, ok, detail)
        log.info("teste da função %s: ok=%s em %d ms", function, ok, ms)
        return {"ok": ok, "detail": detail, "model": r.model, "ms": ms}
