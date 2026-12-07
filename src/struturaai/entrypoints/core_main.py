"""Processo Core. Normalmente iniciado pela interface (que fornece o pipe e a chave)."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys

from struturaai.core.app import CoreApp
from struturaai.shared.ipc.transport import ENV_AUTHKEY, ENV_PIPE
from struturaai.shared.logging_setup import setup_logging
from struturaai.shared.paths import DataPaths
from struturaai.shared.winproc import watch_parent

log = logging.getLogger("struturaai.core")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="struturaai-core")
    parser.add_argument("--parent-pid", type=int, default=0)
    args = parser.parse_args(argv)
    pipe = os.environ.get(ENV_PIPE)
    key_hex = os.environ.pop(ENV_AUTHKEY, None)
    if not pipe or not key_hex:
        print("O Core deve ser iniciado pelo StruturaAI (pipe e chave ausentes).", file=sys.stderr)
        return 2
    paths = DataPaths.default().ensure()
    setup_logging(paths.logs, "core")
    app = CoreApp(paths, pipe, bytes.fromhex(key_hex))

    async def runner() -> None:
        loop = asyncio.get_running_loop()
        watch_parent(args.parent_pid, lambda: loop.call_soon_threadsafe(app.request_stop))
        await app.run()

    try:
        asyncio.run(runner())
    except Exception:
        log.exception("Core encerrado por erro fatal")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
