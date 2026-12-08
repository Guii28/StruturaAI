"""Processo de transcrição. Um pedido JSON por linha na entrada, uma resposta JSON por linha na saída.

Fica fora do Core para que a transcrição não trave o app e para que a memória (RAM e VRAM,
disputada com o Ollama) seja devolvida quando o processo é encerrado.
Tenta a placa de vídeo quando disponível e volta para o processador se ela falhar.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
import time
from typing import Any, BinaryIO


def gpu_libraries_available() -> bool:
    """No Windows a GPU precisa do cuBLAS do CUDA 12; sem ele, nem vale carregar o modelo nela."""
    if sys.platform != "win32":
        return True
    try:
        ctypes.WinDLL("cublas64_12.dll")
    except OSError:
        return False
    return True


class Engine:
    def __init__(self) -> None:
        self._model: Any = None
        self._key: tuple[str, str] | None = None  # pasta do modelo, dispositivo
        self._gpu_failed = False  # recarregar na GPU depois de uma falha pode travar o processo

    def _load(self, model_dir: str, device: str) -> Any:
        if self._key != (model_dir, device):
            from faster_whisper import WhisperModel

            self._model = None
            compute = "int8_float16" if device == "cuda" else "int8"
            self._model = WhisperModel(model_dir, device=device, compute_type=compute, local_files_only=True)
            self._key = (model_dir, device)
        return self._model

    @staticmethod
    def _devices(preference: str) -> list[str]:
        if preference == "cpu":
            return ["cpu"]
        import ctranslate2

        usable = ctranslate2.get_cuda_device_count() > 0 and gpu_libraries_available()
        return ["cuda", "cpu"] if usable else ["cpu"]

    def transcribe(self, path: str, model_dir: str, device: str) -> dict[str, Any]:
        devices = self._devices("cpu" if self._gpu_failed else device)
        for i, dev in enumerate(devices):
            try:
                model = self._load(model_dir, dev)
                segments, _ = model.transcribe(path, language="pt", task="transcribe", beam_size=5,
                                               vad_filter=True, condition_on_previous_text=False)
                # os segmentos são gerados sob demanda: falhas da GPU podem aparecer só aqui
                text = " ".join(s.text.strip() for s in segments).strip()
                return {"text": text, "device": dev}
            except Exception:
                self._model, self._key = None, None
                if i == len(devices) - 1:
                    raise
                self._gpu_failed = True
                print("transcrição na GPU falhou; usando o processador", file=sys.stderr, flush=True)
        raise AssertionError("sem dispositivo")


def serve(stdin: BinaryIO, stdout: BinaryIO, engine: Any) -> None:
    for line in stdin:
        request = json.loads(line)
        started = time.monotonic()
        try:
            reply = engine.transcribe(request["path"], request["model_dir"], request.get("device", "auto"))
            reply.update(ok=True, seconds=round(time.monotonic() - started, 2))
        except Exception as exc:  # noqa: BLE001 - o erro volta para o Core; nunca derruba o processo
            reply = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
        reply["id"] = request.get("id")
        stdout.write(json.dumps(reply).encode("ascii") + b"\n")
        stdout.flush()


def main() -> int:
    os.environ["HF_HUB_OFFLINE"] = "1"  # o modelo é local; nada é buscado na internet
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    # Bibliotecas nativas podem escrever na saída padrão: ela passa a ir para o stderr
    # e só as respostas usam o canal original.
    protocol = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    serve(sys.stdin.buffer, protocol, Engine())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
