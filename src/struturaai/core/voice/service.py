"""Serviço de voz do Core: administra o processo de transcrição e apaga o áudio depois de usar.

O processo é criado no primeiro pedido, reaproveitado nos seguintes e encerrado após um tempo
ocioso ou quando o usuário cancela. Logs registram apenas durações e códigos de erro.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

from struturaai.core.events import EventBus
from struturaai.core.repositories.settings import SettingsRepository
from struturaai.core.voice.models import MODELS, install_command, is_installed, model_dir
from struturaai.shared.paths import DataPaths

log = logging.getLogger(__name__)

CREATE_NO_WINDOW = 0x08000000
ENV_WORKER_MODULE = "STRUTURAAI_VOICE_WORKER_MODULE"  # usado pelos testes
TIMEOUT_S = 600
LINE_LIMIT = 4 * 1024 * 1024


class VoiceError(Exception):
    pass


class WorkerDied(VoiceError):
    pass


def worker_command() -> list[str]:
    module = os.environ.get(ENV_WORKER_MODULE) or "struturaai.core.voice.worker"
    return [sys.executable, "-m", module]


class VoiceService:
    def __init__(self, bus: EventBus, settings: SettingsRepository, paths: DataPaths) -> None:
        self.bus = bus
        self.settings = settings
        self.paths = paths
        self.audio_dir = paths.cache / "voice"
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        for leftover in self.audio_dir.glob("*.wav"):  # gravações que sobraram de uma queda
            leftover.unlink(missing_ok=True)
        self._proc: asyncio.subprocess.Process | None = None
        self._task: asyncio.Task | None = None
        self._request_id = ""
        self._idle: asyncio.TimerHandle | None = None
        self._unloading: asyncio.Task | None = None
        self._gpu_crashed_with = ""  # opção de processamento que derrubou o processo nesta sessão

    # ------------------------------------------------------------------ consulta
    def status(self) -> dict[str, Any]:
        size = self.settings.get_all()["voice.model"]
        directory = model_dir(self.paths.root, size)
        return {
            "model": size,
            "installed": is_installed(directory),
            "model_dir": str(directory),
            "download_mb": MODELS[size].download_mb,
            "source": f"https://huggingface.co/{MODELS[size].repo}",
            "install_command": install_command(size),
            "audio_dir": str(self.audio_dir),
            "busy": self.busy,
            "worker_running": self.worker_running,
        }

    @property
    def busy(self) -> bool:
        return self._task is not None and not self._task.done()

    @property
    def worker_running(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    # ------------------------------------------------------------------ pedidos
    def _audio_file(self, path: str) -> Path:
        file = Path(path).resolve()
        if file.parent != self.audio_dir.resolve() or file.suffix.lower() != ".wav":
            raise VoiceError("Arquivo de áudio fora da pasta de gravações")
        if not file.is_file():
            raise VoiceError("Gravação não encontrada")
        return file

    def transcribe(self, request_id: str, path: str) -> None:
        """Começa a transcrever; o resultado chega no evento voice.changed."""
        file = self._audio_file(path)
        status = self.status()
        if not status["installed"]:
            file.unlink(missing_ok=True)
            raise VoiceError("O modelo de voz ainda não está instalado")
        if self.busy:
            file.unlink(missing_ok=True)
            raise VoiceError("Já existe uma transcrição em andamento")
        self._stop_idle_timer()
        self._request_id = request_id
        self._task = asyncio.get_running_loop().create_task(self._run(request_id, file, status["model_dir"]))
        # a limpeza fica fora da tarefa: vale mesmo se ela for cancelada antes de começar
        self._task.add_done_callback(lambda task: self._finish(task, request_id, file))

    def _finish(self, task: asyncio.Task, request_id: str, file: Path) -> None:
        file.unlink(missing_ok=True)
        if task.cancelled():
            result: dict[str, Any] = {"state": "cancelled"}
        elif task.exception() is not None:
            log.warning("transcrição falhou: %s", type(task.exception()).__name__)
            result = {"state": "error", "error": "Não foi possível transcrever"}
        else:
            result = task.result()
        self._start_idle_timer()
        self.bus.emit("voice.changed", {"request_id": request_id, **result})

    async def cancel(self, request_id: str) -> bool:
        if not self.busy or request_id != self._request_id:
            return False
        task = self._task
        assert task is not None
        task.cancel()
        await asyncio.wait([task])
        return True

    async def close(self) -> None:
        if self.busy:
            await self.cancel(self._request_id)
        self._stop_idle_timer()
        await self._kill_worker()

    # ------------------------------------------------------------------ processo
    async def _run(self, request_id: str, file: Path, directory: str) -> dict[str, Any]:
        try:
            chosen = self.settings.get_all()["voice.device"]
            device = "cpu" if chosen == self._gpu_crashed_with else chosen
            request = {"id": request_id, "path": str(file), "model_dir": directory, "device": device}
            try:
                reply = await asyncio.wait_for(self._ask(request), TIMEOUT_S)
            except WorkerDied:
                if device == "cpu":
                    raise
                log.warning("o processo de voz caiu; usando o processador")
                self._gpu_crashed_with = chosen
                reply = await asyncio.wait_for(self._ask({**request, "device": "cpu"}), TIMEOUT_S)
            if not reply.get("ok"):
                raise VoiceError(reply.get("error") or "falha na transcrição")
            log.info("transcrição concluída em %ss (%s)", reply.get("seconds"), reply.get("device"))
            return {"state": "done", "text": reply.get("text", ""), "device": reply.get("device", "")}
        except asyncio.CancelledError:
            await self._kill_worker()
            raise
        except TimeoutError:
            await self._kill_worker()
            return {"state": "error", "error": "A transcrição demorou demais e foi interrompida"}
        except (VoiceError, OSError, ValueError) as exc:
            log.warning("transcrição falhou: %s", type(exc).__name__)
            await self._kill_worker()
            return {"state": "error", "error": f"Não foi possível transcrever: {exc}"}

    async def _ask(self, request: dict[str, Any]) -> dict[str, Any]:
        proc = await self._ensure_worker()
        assert proc.stdin is not None and proc.stdout is not None
        try:
            proc.stdin.write(json.dumps(request).encode("ascii") + b"\n")
            await proc.stdin.drain()
            line = await proc.stdout.readline()
        except ConnectionError as exc:
            await self._kill_worker()
            raise WorkerDied("o processo de transcrição foi encerrado") from exc
        if not line:
            await self._kill_worker()
            raise WorkerDied("o processo de transcrição foi encerrado")
        return json.loads(line)

    async def _ensure_worker(self) -> asyncio.subprocess.Process:
        if self.worker_running:
            assert self._proc is not None
            return self._proc
        flags = CREATE_NO_WINDOW if sys.platform == "win32" else 0
        with open(self.paths.logs / "voice-stderr.log", "wb") as err:
            self._proc = await asyncio.create_subprocess_exec(
                *worker_command(), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=err, creationflags=flags, limit=LINE_LIMIT)
        log.info("processo de voz iniciado (pid %d)", self._proc.pid)
        return self._proc

    async def _kill_worker(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
        await proc.wait()
        log.info("processo de voz encerrado")

    def _start_idle_timer(self) -> None:
        self._stop_idle_timer()
        if not self.worker_running:
            return
        delay = self.settings.get_all()["voice.idle_unload_s"]
        loop = asyncio.get_running_loop()
        self._idle = loop.call_later(delay, self._unload_later)

    def _unload_later(self) -> None:
        self._unloading = asyncio.get_running_loop().create_task(self._unload_if_idle())

    def _stop_idle_timer(self) -> None:
        if self._idle is not None:
            self._idle.cancel()
            self._idle = None

    async def _unload_if_idle(self) -> None:
        if not self.busy:
            await self._kill_worker()
