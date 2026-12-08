"""Voz na interface: grava o microfone, entrega o áudio ao Core e devolve o texto transcrito.

O áudio fica só na pasta de cache do app e o Core o apaga assim que termina de usar.
"""

from __future__ import annotations

import logging
import wave
from pathlib import Path
from typing import Any

import numpy as np
from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtMultimedia import QAudio, QAudioFormat, QAudioSource, QMediaDevices

from struturaai.shared.ids import new_id
from struturaai.ui.controllers import AppController, _err_text
from struturaai.ui.core_link import CoreLink

log = logging.getLogger(__name__)

MAX_SECONDS = 120
MIN_SECONDS = 0.4
TAIL_MS = 300  # continua gravando um instante após o clique, para não cortar o fim da fala
SILENCE_PEAK = 100  # de 32767; abaixo disso o microfone não captou nada


def to_mono_int16(raw: bytes, sample_format: QAudioFormat.SampleFormat, channels: int) -> np.ndarray:
    """Converte o que o dispositivo entregou para amostras mono de 16 bits."""
    fmt = QAudioFormat.SampleFormat
    dtype = {fmt.UInt8: np.uint8, fmt.Int16: np.int16, fmt.Int32: np.int32, fmt.Float: np.float32}[sample_format]
    usable = len(raw) - len(raw) % (np.dtype(dtype).itemsize * channels)
    data = np.frombuffer(raw[:usable], dtype=dtype).astype(np.float64)
    if sample_format == fmt.UInt8:
        data = (data - 128) * 256
    elif sample_format == fmt.Int32:
        data = data / 65536
    elif sample_format == fmt.Float:
        data = data * 32767
    mono = data.reshape(-1, channels).mean(axis=1)
    return np.clip(mono, -32768, 32767).astype(np.int16)


class Recorder(QObject):
    """Captura do microfone pelo Qt Multimedia."""

    level = Signal(float)  # 0 a 1

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._source: QAudioSource | None = None
        self._format = QAudioFormat()
        self._device = None
        self._chunks: list[bytes] = []

    def devices(self) -> list[str]:
        return [d.description() for d in QMediaDevices.audioInputs()]

    def start(self, device_name: str = "") -> str:
        """Começa a gravar. Devolve '' ou a mensagem de erro."""
        inputs = QMediaDevices.audioInputs()
        device = next((d for d in inputs if d.description() == device_name), None)
        device = device or QMediaDevices.defaultAudioInput()
        if not inputs or device.isNull():
            return "Nenhum microfone encontrado"
        wanted = QAudioFormat()
        wanted.setSampleRate(16000)
        wanted.setChannelCount(1)
        wanted.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        self._format = wanted if device.isFormatSupported(wanted) else device.preferredFormat()
        self._chunks = []
        self._source = QAudioSource(device, self._format, self)
        stream = self._source.start()
        if stream is None or self._source.error() == QAudio.Error.OpenError:
            self.abort()
            return ("Não foi possível abrir o microfone. Verifique se o Windows permite o acesso em "
                    "Configurações > Privacidade e segurança > Microfone.")
        self._device = stream
        stream.readyRead.connect(self._read)
        return ""

    def _read(self) -> None:
        if self._device is None:
            return
        chunk = bytes(self._device.readAll())
        if not chunk:
            return
        self._chunks.append(chunk)
        samples = to_mono_int16(chunk, self._format.sampleFormat(), self._format.channelCount())
        if samples.size:
            rms = float(np.sqrt(np.mean(samples.astype(np.float64) ** 2)))
            self.level.emit(min(1.0, rms / 6000))

    def stop(self) -> tuple[np.ndarray, int]:
        """Encerra a gravação e devolve (amostras mono de 16 bits, taxa em Hz)."""
        self._read()
        raw, fmt = b"".join(self._chunks), self._format
        self.abort()
        if not raw:
            return np.zeros(0, dtype=np.int16), 16000
        return to_mono_int16(raw, fmt.sampleFormat(), fmt.channelCount()), fmt.sampleRate()

    def abort(self) -> None:
        source, self._source, self._device = self._source, None, None
        self._chunks = []
        if source is not None:
            source.stop()
            source.deleteLater()


class VoiceController(QObject):
    changed = Signal()
    elapsedChanged = Signal()
    levelChanged = Signal()
    transcribed = Signal(str, str)  # quem pediu, texto

    def __init__(self, link: CoreLink, app: AppController, recorder: Recorder | None = None) -> None:
        super().__init__()
        self._link = link
        self._app = app
        self.recorder = recorder or Recorder(self)
        self.recorder.level.connect(self._on_level)
        self._status: dict[str, Any] = {}
        self._state = "idle"  # idle | recording | transcribing
        self._owner = ""
        self._request_id = ""
        self._ticks = 0
        self._level = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self._tick)
        self._tail = QTimer(self)
        self._tail.setSingleShot(True)
        self._tail.setInterval(TAIL_MS)
        self._tail.timeout.connect(self._finish_recording)
        link.ready.connect(self._on_ready)
        link.event.connect(self._on_event)

    # ------------------------------------------------------------------ propriedades
    @Property(str, notify=changed)
    def state(self) -> str:
        return self._state

    @Property(str, notify=changed)
    def owner(self) -> str:
        return self._owner

    @Property(bool, notify=changed)
    def installed(self) -> bool:
        return bool(self._status.get("installed"))

    @Property("QVariantMap", notify=changed)
    def info(self) -> dict:
        return self._status

    @Property("QStringList", notify=changed)
    def devices(self) -> list:
        return self.recorder.devices()

    @Property(int, notify=elapsedChanged)
    def elapsed(self) -> int:
        return self._ticks // 5

    @Property(float, notify=levelChanged)
    def level(self) -> float:
        return self._level

    # ------------------------------------------------------------------ eventos
    def _on_ready(self) -> None:
        # o Core reiniciou: a transcrição pendente se perdeu; uma gravação em curso continua
        if self._state == "transcribing":
            self._reset()
            self._app.toast.emit("error", "A transcrição foi interrompida. Grave novamente.")
        self.refresh()

    def _on_event(self, name: str, data: dict) -> None:
        if name == "settings.changed":
            self.refresh()
        elif name == "voice.changed" and self._request_id and data.get("request_id") == self._request_id:
            owner = self._owner
            self._reset()
            if data["state"] == "error":
                self._app.toast.emit("error", data.get("error") or "Falha na transcrição")
            elif data["state"] == "done":
                if data.get("text"):
                    self.transcribed.emit(owner, data["text"])
                else:
                    self._app.toast.emit("info", "Não identifiquei fala na gravação")

    def _on_level(self, value: float) -> None:
        self._level = value
        self.levelChanged.emit()

    def _tick(self) -> None:
        self._ticks += 1
        if self._ticks % 5 == 0:
            self.elapsedChanged.emit()
        if self._ticks >= MAX_SECONDS * 5:
            self.stop()

    def _set_state(self, state: str) -> None:
        self._state = state
        self.changed.emit()

    def _reset(self) -> None:
        self._timer.stop()
        self._tail.stop()
        if self._state == "recording":
            self.recorder.abort()
        self._request_id = ""
        self._owner = ""
        self._level = 0.0
        self.levelChanged.emit()
        self._set_state("idle")

    # ------------------------------------------------------------------ ações
    @Slot()
    def refresh(self) -> None:
        def done(v, err) -> None:
            if not err:
                self._status = v
                self.changed.emit()

        self._link.call("voice.status", None, done)

    @Slot(str)
    def start(self, owner: str) -> None:
        if self._state != "idle":
            return
        if not self.installed:
            self.refresh()
            return
        error = self.recorder.start(self._app.settings.get("voice.input_device", ""))
        if error:
            self._app.toast.emit("error", error)
            return
        self._owner = owner
        self._ticks = 0
        self.elapsedChanged.emit()
        self._timer.start()
        self._set_state("recording")

    @Slot()
    def stop(self) -> None:
        """Termina a gravação (após um instante) e pede a transcrição."""
        if self._state != "recording" or self._tail.isActive():
            return
        self._timer.stop()
        self._tail.start()

    def _finish_recording(self) -> None:
        if self._state != "recording":
            return
        samples, rate = self.recorder.stop()
        if samples.size < rate * MIN_SECONDS:
            self._reset_after_recording("info", "Gravação muito curta")
            return
        if int(np.abs(samples.astype(np.int32)).max()) < SILENCE_PEAK:
            self._reset_after_recording(
                "error", "Não captei nenhum som. Verifique o microfone escolhido em Configurações > Voz.")
            return
        request_id = new_id()
        try:
            path = self._write_wav(request_id, samples, rate)
        except (OSError, KeyError) as exc:
            log.warning("não foi possível salvar a gravação: %s", type(exc).__name__)
            self._reset_after_recording("error", "Não foi possível salvar a gravação")
            return
        self._request_id = request_id
        self._set_state("transcribing")

        def done(_, err) -> None:
            if not err:
                return
            path.unlink(missing_ok=True)
            if self._request_id == request_id:
                self._reset()
                self._app.toast.emit("error", _err_text(err))

        self._link.call("voice.transcribe", {"request_id": request_id, "path": str(path)}, done)

    def _reset_after_recording(self, kind: str, message: str) -> None:
        self._state = "idle"  # o gravador já foi encerrado
        self._reset()
        self._app.toast.emit(kind, message)

    def _write_wav(self, request_id: str, samples: np.ndarray, rate: int) -> Path:
        path = Path(self._status["audio_dir"]) / f"{request_id}.wav"
        with wave.open(str(path), "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(rate)
            f.writeframes(samples.tobytes())
        return path

    @Slot()
    def cancel(self) -> None:
        if self._state == "transcribing":
            self._link.call("voice.cancel", {"request_id": self._request_id}, None)
        if self._state != "idle":
            self._reset()

    @Slot()
    def copyInstallCommand(self) -> None:
        QGuiApplication.clipboard().setText(self._status.get("install_command", ""))
        self._app.toast.emit("info", "Comando copiado")
