"""Fila de trabalhos em segundo plano (tabela `job`), sobrevive a reinícios.

- Um trabalho por vez, por ordem de prioridade (menor primeiro) e de criação.
- Enquanto uma resposta do chat está sendo gerada, a fila espera: a GPU fica com o chat.
- Ollama fora do ar: o trabalho volta para a fila sem contar tentativa.
- Outras falhas: até MAX_ATTEMPTS tentativas, com espera crescente.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import orjson

from struturaai.core.ai.ollama.client import OllamaUnavailable
from struturaai.core.db.connection import transaction
from struturaai.core.events import EventBus
from struturaai.shared.ids import new_id
from struturaai.shared.timeutil import utc_now_iso

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
BACKOFF_S = (15, 60, 300)
IDLE_POLL_S = 30.0
BUSY_POLL_S = 0.5

JobHandler = Callable[[dict[str, Any]], Awaitable[None]]


class RetryLater(Exception):
    """O trabalho não pode rodar agora (ex.: falta o modelo); tenta de novo mais tarde."""


def _later(seconds: float) -> str:
    return (datetime.now(UTC) + timedelta(seconds=seconds)).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class JobQueue:
    def __init__(self, conn: sqlite3.Connection, bus: EventBus, busy: Callable[[], bool]) -> None:
        self.conn = conn
        self._bus = bus
        self._busy = busy
        self._handlers: dict[str, JobHandler] = {}
        self._idle: list[Callable[[], Awaitable[bool]]] = []
        self._wake = asyncio.Event()
        self._task: asyncio.Task | None = None
        self.paused = False
        self.current: dict[str, Any] | None = None

    def register(self, kind: str, handler: JobHandler) -> None:
        self._handlers[kind] = handler

    def on_idle(self, fn: Callable[[], Awaitable[bool]]) -> None:
        """Tarefa de manutenção chamada quando a fila está vazia. Devolve True se fez algo."""
        self._idle.append(fn)

    def enqueue(self, kind: str, payload: dict[str, Any], priority: int = 100,
                dedupe: bool = True) -> str | None:
        data = orjson.dumps(payload).decode()
        if dedupe and self.conn.execute(
                "SELECT 1 FROM job WHERE kind=? AND payload=? AND status IN ('pending','running')",
                (kind, data)).fetchone():
            return None
        jid = new_id()
        with transaction(self.conn):
            self.conn.execute("INSERT INTO job(id, kind, payload, priority, status, created_at) VALUES "
                              "(?,?,?,?,'pending',?)", (jid, kind, data, priority, utc_now_iso()))
        self._wake.set()
        return jid

    def stats(self) -> dict[str, int]:
        out = {r[0]: r[1] for r in self.conn.execute("SELECT status, COUNT(*) FROM job GROUP BY status")}
        return {"pending": out.get("pending", 0), "running": out.get("running", 0),
                "failed": out.get("failed", 0), "done": out.get("done", 0)}

    def start(self) -> None:
        with transaction(self.conn):
            self.conn.execute("UPDATE job SET status='pending' WHERE status='running'")
            # mantém o histórico curto
            self.conn.execute("DELETE FROM job WHERE status='done' AND created_at < ?", (_later(-7 * 86400),))
        self._task = asyncio.get_running_loop().create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

    def wake(self) -> None:
        self._wake.set()

    async def drain(self, timeout: float = 30.0) -> None:
        """Processa a fila até esvaziar (usado nos testes)."""
        end = asyncio.get_running_loop().time() + timeout
        while asyncio.get_running_loop().time() < end:
            if not self._next() and self.current is None:
                return
            self._wake.set()
            await asyncio.sleep(0.05)

    def _next(self) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM job WHERE status='pending' AND (run_after IS NULL OR run_after<=?) "
            "ORDER BY priority, created_at LIMIT 1", (utc_now_iso(),)).fetchone()

    async def _loop(self) -> None:
        while True:
            try:
                did = await self._step()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.exception("falha na fila de trabalhos")
                did = False
            if did:
                await asyncio.sleep(0)
                continue
            if self._busy() and not self.paused:
                await asyncio.sleep(BUSY_POLL_S)   # o chat está respondendo: tenta de novo logo
                continue
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=IDLE_POLL_S)
            except TimeoutError:
                pass

    async def _step(self) -> bool:
        if self.paused or self._busy():
            return False
        row = self._next()
        if row is None:
            for fn in self._idle:
                if self._busy():
                    return False
                try:
                    if await fn():
                        return True
                except OllamaUnavailable:
                    return False
                except Exception:  # noqa: BLE001
                    log.exception("falha na manutenção em segundo plano")
            return False
        handler = self._handlers.get(row["kind"])
        jid = row["id"]
        if handler is None:
            self._finish(jid, "failed", "tipo de trabalho desconhecido")
            return True
        self.current = {"id": jid, "kind": row["kind"]}
        with transaction(self.conn):
            self.conn.execute("UPDATE job SET status='running', attempts=attempts+1 WHERE id=?", (jid,))
        try:
            await handler(orjson.loads(row["payload"]))
        except (OllamaUnavailable, RetryLater) as exc:
            with transaction(self.conn):
                self.conn.execute("UPDATE job SET status='pending', attempts=attempts-1, run_after=?, last_error=? "
                                  "WHERE id=?", (_later(60), str(exc)[:300], jid))
        except asyncio.CancelledError:
            with transaction(self.conn):
                self.conn.execute("UPDATE job SET status='pending', attempts=attempts-1 WHERE id=?", (jid,))
            raise
        except Exception as exc:  # noqa: BLE001
            attempts = row["attempts"] + 1
            log.warning("trabalho %s falhou (tentativa %d): %s", row["kind"], attempts, type(exc).__name__)
            if attempts >= MAX_ATTEMPTS:
                self._finish(jid, "failed", f"{type(exc).__name__}: {exc}"[:300])
            else:
                with transaction(self.conn):
                    self.conn.execute("UPDATE job SET status='pending', run_after=?, last_error=? WHERE id=?",
                                      (_later(BACKOFF_S[attempts - 1]), str(exc)[:300], jid))
        else:
            self._finish(jid, "done", None)
        finally:
            self.current = None
        self._bus.emit("jobs.changed", self.stats())
        return True

    def _finish(self, jid: str, status: str, error: str | None) -> None:
        with transaction(self.conn):
            self.conn.execute("UPDATE job SET status=?, last_error=? WHERE id=?", (status, error, jid))
