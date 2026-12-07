"""Inicia o processo Core com um pipe exclusivo e uma chave de sessão."""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from struturaai.shared.ipc.transport import ENV_AUTHKEY, ENV_PIPE, new_authkey, new_pipe_name
from struturaai.shared.paths import DataPaths

CREATE_NO_WINDOW = 0x08000000


@dataclass
class CoreProcess:
    process: subprocess.Popen
    pipe: str
    authkey: bytes

    @property
    def pid(self) -> int:
        return self.process.pid

    def alive(self) -> bool:
        return self.process.poll() is None


def core_command() -> list[str]:
    if getattr(sys, "frozen", False):  # empacotado: struturaai-core.exe ao lado do executável
        return [str(Path(sys.executable).with_name("struturaai-core.exe"))]
    return [sys.executable, "-m", "struturaai.entrypoints.core_main"]


def launch_core(data_dir: Path | None = None, extra_env: dict[str, str] | None = None) -> CoreProcess:
    pipe = new_pipe_name()
    key = new_authkey()
    env = os.environ.copy()
    env[ENV_PIPE] = pipe
    env[ENV_AUTHKEY] = key.hex()
    if data_dir is not None:
        env["STRUTURAAI_DATA_DIR"] = str(data_dir)
    if extra_env:
        env.update(extra_env)
    cmd = core_command() + ["--parent-pid", str(os.getpid())]
    flags = CREATE_NO_WINDOW if sys.platform == "win32" else 0
    logs = DataPaths(data_dir).logs if data_dir is not None else DataPaths.default().logs
    logs.mkdir(parents=True, exist_ok=True)
    # Erros antes do sistema de logs iniciar (ex.: falha de importação) ficam neste arquivo.
    with open(logs / "core-stderr.log", "ab") as err:
        proc = subprocess.Popen(cmd, env=env, creationflags=flags,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err)
    return CoreProcess(proc, pipe, key)
