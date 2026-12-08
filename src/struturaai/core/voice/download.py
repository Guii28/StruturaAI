"""Instalação do modelo de voz, feita pelo usuário no terminal.

    uv run python -m struturaai.core.voice.download small

Mostra origem, tamanho e destino e só baixa depois da confirmação.
"""

from __future__ import annotations

import argparse
import os

from struturaai.core.voice.models import MODELS, is_installed, model_dir
from struturaai.shared.paths import DataPaths

FILES = ["config.json", "model.bin", "tokenizer.json", "vocabulary.*", "preprocessor_config.json"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Baixa o modelo de transcrição de voz do StruturaAI.")
    parser.add_argument("tamanho", nargs="?", default="small", choices=sorted(MODELS))
    parser.add_argument("--sim", action="store_true", help="não pedir confirmação")
    args = parser.parse_args(argv)

    info = MODELS[args.tamanho]
    target = model_dir(DataPaths.default().root, info.size)
    if is_installed(target):
        print(f"O modelo '{info.size}' já está instalado em {target}")
        return 0
    print(f"Modelo:  {info.size} (cerca de {info.download_mb} MB)")
    print(f"Origem:  https://huggingface.co/{info.repo}")
    print(f"Destino: {target}")
    if not args.sim and input("Baixar agora? [s/N] ").strip().lower() not in ("s", "sim"):
        print("Nada foi baixado.")
        return 1

    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    from huggingface_hub import snapshot_download

    snapshot_download(repo_id=info.repo, local_dir=target, allow_patterns=FILES)
    if not is_installed(target):
        print("O download terminou incompleto. Execute o comando novamente.")
        return 1
    print("Modelo instalado. O microfone do StruturaAI já pode ser usado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
