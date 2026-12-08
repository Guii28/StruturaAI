"""Voz: serviço do Core com processo simulado, modelo ausente, GPU com falha e conversão de áudio."""

from __future__ import annotations

import asyncio
import io
import json
import wave
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtMultimedia import QAudioFormat

from struturaai.core.events import EventBus
from struturaai.core.settings_schema import defaults, validate_value
from struturaai.core.voice import download, models, worker
from struturaai.core.voice.service import ENV_WORKER_MODULE, VoiceError, VoiceService
from struturaai.shared.paths import DataPaths
from struturaai.ui.voice_controller import to_mono_int16

TESTS = Path(__file__).resolve().parents[1]


class Settings:
    def __init__(self) -> None:
        self.values = defaults()

    def get_all(self) -> dict:
        return dict(self.values)


def install_fake_model(root: Path, size: str = "small") -> None:
    directory = models.model_dir(root, size)
    directory.mkdir(parents=True)
    for name in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt"):
        (directory / name).write_bytes(b"x")


def make_wav(path: Path) -> Path:
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(16000)
        f.writeframes(b"\x00\x10" * 16000)
    return path


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setenv(ENV_WORKER_MODULE, "fixtures.fake_voice_worker")
    monkeypatch.setenv("PYTHONPATH", str(TESTS))
    paths = DataPaths(tmp_path / "dados").ensure()
    events: list[tuple[str, dict]] = []
    bus = EventBus()
    bus.subscribe(lambda _, name, data: events.append((name, data)))
    svc = VoiceService(bus, Settings(), paths)
    svc.events = events
    return svc


def behave(svc: VoiceService, **cfg) -> None:
    (svc.audio_dir / "fake_voice.json").write_text(json.dumps(cfg), encoding="utf-8")


async def result_of(svc: VoiceService, request_id: str, timeout: float = 30) -> dict:
    async with asyncio.timeout(timeout):
        while True:
            for name, data in svc.events:
                if name == "voice.changed" and data["request_id"] == request_id:
                    return data
            await asyncio.sleep(0.02)


def run(svc: VoiceService, coro) -> None:
    async def main() -> None:
        try:
            await coro
        finally:
            await svc.close()

    asyncio.run(main())


def test_sem_modelo_nao_inicia_processo_e_apaga_audio(service):
    async def scenario() -> None:
        status = service.status()
        assert status["installed"] is False
        assert status["download_mb"] == 485 and "Systran/faster-whisper-small" in status["source"]
        audio = make_wav(service.audio_dir / "a.wav")
        with pytest.raises(VoiceError, match="não está instalado"):
            service.transcribe("a", str(audio))
        assert not audio.exists() and not service.worker_running

    run(service, scenario())


def test_transcreve_reaproveita_processo_e_apaga_audio(service):
    install_fake_model(service.paths.root)

    async def scenario() -> None:
        behave(service, text="marcar reunião amanhã às 9h")
        audio = make_wav(service.audio_dir / "a.wav")
        service.transcribe("a", str(audio))
        first = await result_of(service, "a")
        assert first["state"] == "done" and first["text"] == "marcar reunião amanhã às 9h"
        assert not audio.exists()
        pid = service._proc.pid
        service.transcribe("b", str(make_wav(service.audio_dir / "b.wav")))
        await result_of(service, "b")
        assert service._proc.pid == pid
        await service._unload_if_idle()  # o que o temporizador de ociosidade faz
        assert not service.worker_running

    run(service, scenario())


def test_cancelar_encerra_o_processo(service):
    install_fake_model(service.paths.root)

    async def scenario() -> None:
        behave(service, delay=60)
        audio = make_wav(service.audio_dir / "a.wav")
        service.transcribe("a", str(audio))
        with pytest.raises(VoiceError, match="em andamento"):
            service.transcribe("b", str(make_wav(service.audio_dir / "b.wav")))
        await asyncio.sleep(0.5)
        assert await service.cancel("outro") is False
        assert await service.cancel("a") is True
        assert (await result_of(service, "a"))["state"] == "cancelled"
        assert not audio.exists() and not service.worker_running and not service.busy

    run(service, scenario())


def test_cancelar_antes_de_comecar_apaga_o_audio_e_avisa(service):
    install_fake_model(service.paths.root)

    async def scenario() -> None:
        audio = make_wav(service.audio_dir / "a.wav")
        service.transcribe("a", str(audio))
        assert await service.cancel("a") is True  # sem deixar a tarefa rodar
        assert (await result_of(service, "a", timeout=2))["state"] == "cancelled"
        assert not audio.exists()

    run(service, scenario())


def test_erro_do_modelo_e_queda_na_gpu(service):
    install_fake_model(service.paths.root)

    async def scenario() -> None:
        behave(service, error="modelo corrompido")
        service.transcribe("a", str(make_wav(service.audio_dir / "a.wav")))
        failed = await result_of(service, "a")
        assert failed["state"] == "error" and "modelo corrompido" in failed["error"]
        behave(service, crash_unless_cpu=True, text="voltou no processador")
        service.transcribe("b", str(make_wav(service.audio_dir / "b.wav")))
        assert (await result_of(service, "b"))["text"] == "voltou no processador"
        assert service._gpu_crashed_with == "auto"  # os próximos pedidos vão direto ao processador

    run(service, scenario())


def test_recusa_arquivo_fora_da_pasta(service, tmp_path):
    install_fake_model(service.paths.root)
    outside = make_wav(tmp_path / "fora.wav")

    async def scenario() -> None:
        with pytest.raises(VoiceError, match="fora da pasta"):
            service.transcribe("a", str(outside))
        assert outside.exists()  # nunca apaga arquivo de fora

    run(service, scenario())


def test_gravacoes_antigas_sao_apagadas_ao_iniciar(service):
    leftover = make_wav(service.audio_dir / "velho.wav")
    VoiceService(EventBus(), Settings(), service.paths)
    assert not leftover.exists()


def test_motor_volta_para_o_processador_quando_a_gpu_falha(monkeypatch):
    loaded: list[str] = []

    class Segment:
        text = " olá "

    class Model:
        def __init__(self, device: str) -> None:
            self.device = device

        def transcribe(self, *_, **kwargs):
            assert kwargs["language"] == "pt"
            if self.device == "cuda":
                raise RuntimeError("cublas64_12.dll não encontrada")
            return iter([Segment()]), None

    engine = worker.Engine()
    monkeypatch.setattr(worker.Engine, "_devices", staticmethod(lambda _: ["cuda", "cpu"]))
    monkeypatch.setattr(engine, "_load", lambda _, device: loaded.append(device) or Model(device))
    assert engine.transcribe("a.wav", "m", "auto") == {"text": "olá", "device": "cpu"}
    assert loaded == ["cuda", "cpu"]
    monkeypatch.setattr(worker.Engine, "_devices", staticmethod(
        lambda pref: ["cpu"] if pref == "cpu" else ["cuda", "cpu"]))
    engine.transcribe("b.wav", "m", "auto")
    assert loaded == ["cuda", "cpu", "cpu"]  # depois de falhar, não volta à GPU


def test_sem_as_bibliotecas_cuda_usa_o_processador(monkeypatch):
    import ctranslate2

    monkeypatch.setattr(ctranslate2, "get_cuda_device_count", lambda: 1)
    monkeypatch.setattr(worker, "gpu_libraries_available", lambda: False)
    assert worker.Engine._devices("auto") == ["cpu"] and worker.Engine._devices("cuda") == ["cpu"]


def test_protocolo_do_processo():
    class Engine:
        def transcribe(self, path, model_dir, device):
            if path == "ruim":
                raise ValueError("áudio inválido")
            return {"text": "ação", "device": device}

    requests = [{"id": "1", "path": "bom", "model_dir": "m", "device": "cpu"},
                {"id": "2", "path": "ruim", "model_dir": "m"}]
    out = io.BytesIO()
    worker.serve(io.BytesIO(b"".join(json.dumps(r).encode() + b"\n" for r in requests)), out, Engine())
    first, second = [json.loads(line) for line in out.getvalue().splitlines()]
    assert first["ok"] and first["text"] == "ação" and first["id"] == "1"
    assert not second["ok"] and "áudio inválido" in second["error"]


def test_download_so_com_confirmacao(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("STRUTURAAI_DATA_DIR", str(tmp_path))
    monkeypatch.setattr("builtins.input", lambda _: "n")
    assert download.main(["small"]) == 1
    printed = capsys.readouterr().out
    assert "485 MB" in printed and "Nada foi baixado" in printed
    assert not (tmp_path / "models").exists()


def test_configuracoes_de_voz():
    values = defaults()
    assert values["voice.model"] == "small" and values["voice.auto_send"] is False
    with pytest.raises(ValueError):
        validate_value("voice.device", "tpu")


def test_conversao_de_audio():
    fmt = QAudioFormat.SampleFormat
    stereo = np.array([1000, 3000, -2000, -4000], dtype=np.int16).tobytes()
    assert to_mono_int16(stereo, fmt.Int16, 2).tolist() == [2000, -3000]
    floats = np.array([0.5, -1.0, 2.0], dtype=np.float32).tobytes()
    assert to_mono_int16(floats, fmt.Float, 1).tolist() == [16383, -32767, 32767]
    assert to_mono_int16(stereo[:3], fmt.Int16, 1).tolist() == [1000]  # sobra incompleta ignorada
