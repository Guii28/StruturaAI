"""Barramento de eventos do Core → interface, com número de sequência e histórico curto
para que a interface recupere o que perdeu após uma reconexão (events.since)."""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable
from typing import Any

Listener = Callable[[int, str, dict[str, Any]], None]


class EventBus:
    def __init__(self, history: int = 2000) -> None:
        self._seq = 0
        self._history: deque[tuple[int, str, dict[str, Any]]] = deque(maxlen=history)
        self._listeners: list[Listener] = []
        self._lock = threading.Lock()

    @property
    def seq(self) -> int:
        return self._seq

    def subscribe(self, listener: Listener) -> Callable[[], None]:
        with self._lock:
            self._listeners.append(listener)

        def unsubscribe() -> None:
            with self._lock:
                if listener in self._listeners:
                    self._listeners.remove(listener)

        return unsubscribe

    def emit(self, name: str, data: dict[str, Any] | None = None) -> int:
        data = data or {}
        with self._lock:
            self._seq += 1
            seq = self._seq
            self._history.append((seq, name, data))
            listeners = list(self._listeners)
        for listener in listeners:
            listener(seq, name, data)
        return seq

    def since(self, seq: int) -> tuple[list[dict[str, Any]], bool]:
        """Eventos após `seq`. O booleano indica se o histórico foi suficiente (sem lacuna)."""
        with self._lock:
            items = [e for e in self._history if e[0] > seq]
            complete = not self._history or self._history[0][0] <= seq + 1 or seq >= self._seq
        return [{"seq": s, "name": n, "data": d} for s, n, d in items], complete
