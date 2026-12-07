"""Auxiliares dos testes de integração."""

from __future__ import annotations

import queue
import time

from struturaai.shared.core_launcher import launch_core
from struturaai.shared.ipc.client import RpcClient


class Core:
    def __init__(self, data_dir):
        self.events: queue.Queue = queue.Queue()
        self.proc = launch_core(data_dir)
        self.client = RpcClient(self.proc.pipe, self.proc.authkey,
                                on_event=lambda s, n, d: self.events.put((n, d)))
        self.client.connect()

    def call(self, method, params=None, timeout=15):
        return self.client.call(method, params, timeout)

    def wait_event(self, name, pred=lambda d: True, timeout=10):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                n, d = self.events.get(timeout=0.2)
            except queue.Empty:
                continue
            if n == name and pred(d):
                return d
        raise AssertionError(f"evento {name} não chegou")

    def stop(self):
        try:
            self.call("system.shutdown")
        except Exception:  # noqa: BLE001
            pass
        self.client.close()
        try:
            self.proc.process.wait(10)
        except Exception:  # noqa: BLE001
            self.proc.process.kill()
