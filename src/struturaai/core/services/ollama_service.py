"""Estado do Ollama: disponibilidade, modelos instalados e modelos carregados.

Verifica periodicamente; avisa a interface por eventos apenas quando algo muda
(Ollama ligou/desligou, modelo instalado/removido, modelo carregado/descarregado).
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from struturaai.core.ai.ollama.client import OllamaClient, OllamaError, OllamaUnavailable
from struturaai.core.events import EventBus

log = logging.getLogger(__name__)

POLL_CONNECTED_S = 10.0
POLL_DISCONNECTED_S = 4.0


class OllamaService:
    def __init__(self, bus: EventBus, base_url: str, timeout_s: float = 300.0,
                 client_factory=OllamaClient) -> None:
        self._bus = bus
        self._factory = client_factory
        self._timeout = timeout_s
        self.client: OllamaClient = client_factory(base_url, timeout_s)
        self.state = "checking"
        self.version = ""
        self.error = ""
        self.models: list[dict[str, Any]] = []
        self.running: list[dict[str, Any]] = []
        self._details: dict[str, dict[str, Any]] = {}  # digest -> capacidades e contexto (cache)
        self._task: asyncio.Task | None = None
        self._wake = asyncio.Event()
        self._stopping = False

    @property
    def base_url(self) -> str:
        return self.client.base_url

    def status(self) -> dict[str, Any]:
        return {"state": self.state, "version": self.version, "base_url": self.base_url, "error": self.error}

    def start(self) -> None:
        self._task = asyncio.get_running_loop().create_task(self._loop())

    async def stop(self) -> None:
        self._stopping = True
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            except Exception:  # noqa: BLE001 - encerrando: nada mais a fazer com a verificação
                log.debug("verificação do Ollama encerrada com erro", exc_info=True)
        await self.client.aclose()

    async def set_base_url(self, url: str, timeout_s: float | None = None) -> None:
        old = self.client
        if timeout_s:
            self._timeout = timeout_s
        self.client = self._factory(url, self._timeout)
        await old.aclose()
        self.state = "checking"
        self._emit_status()
        await self.refresh()

    async def refresh(self) -> dict[str, Any]:
        """Verifica agora (também usado pelo botão 'Atualizar lista')."""
        client = self.client
        try:
            version = await client.version()
            models = [m.to_dict() for m in await client.list_models()]
            running = [r.to_dict() for r in await client.running_models()]
            for m in models:
                m.update(await self._model_details(client, m))
        except (OllamaUnavailable, OllamaError) as exc:
            if client is self.client:  # ignora o resultado de um endereço que já foi trocado
                self._set_disconnected(str(exc))
        else:
            if client is not self.client:
                return {"status": self.status(), "models": self.models, "running": self.running}
            changed_state = self.state != "connected" or self.version != version
            self.state, self.version, self.error = "connected", version, ""
            if changed_state:
                log.info("Ollama conectado (versão %s)", version)
                self._emit_status()
            if models != self.models or running != self.running:
                self.models, self.running = models, running
                self._bus.emit("ollama.models", {"models": models, "running": running})
        return {"status": self.status(), "models": self.models, "running": self.running}

    async def _model_details(self, client: OllamaClient, model: dict[str, Any]) -> dict[str, Any]:
        """Capacidades (conversa, embeddings, visão, ferramentas, raciocínio) e contexto máximo.
        Consultado uma vez por versão do modelo (digest)."""
        key = model.get("digest") or model["name"]
        if key not in self._details:
            try:
                info = await client.show(model["name"])
                self._details[key] = {"capabilities": info["capabilities"],
                                      "context_length": info["context_length"]}
            except OllamaError:
                return {"capabilities": [], "context_length": None}
        return self._details[key]

    def can_chat(self, name: str) -> bool:
        for m in self.models:
            if m["name"] == name:
                caps = m.get("capabilities") or []
                return not caps or "completion" in caps
        return False

    def wake(self) -> None:
        self._wake.set()

    def has_model(self, name: str) -> bool:
        return any(m["name"] == name for m in self.models)

    def _set_disconnected(self, error: str) -> None:
        if self.state != "disconnected" or self.error != error:
            log.info("Ollama indisponível")
            self.state, self.error = "disconnected", error
            self._emit_status()

    def _emit_status(self) -> None:
        self._bus.emit("ollama.status", self.status())

    async def _loop(self) -> None:
        while not self._stopping:
            await self.refresh()
            delay = POLL_CONNECTED_S if self.state == "connected" else POLL_DISCONNECTED_S
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=delay)
            except TimeoutError:
                pass
