"""Utilidades de processo no Windows (ctypes, sem dependências externas)."""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
from collections.abc import Callable

log = logging.getLogger(__name__)

SYNCHRONIZE = 0x00100000
PROCESS_SET_QUOTA = 0x0100
PROCESS_TERMINATE = 0x0001
INFINITE = 0xFFFFFFFF
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JOB_OBJECT_LIMIT_BREAKAWAY_OK = 0x0800   # o instalador da atualização precisa sobreviver ao app
JobObjectExtendedLimitInformation = 9


def watch_parent(parent_pid: int, on_exit: Callable[[], None]) -> None:
    """Chama on_exit quando o processo pai terminar (o Core nunca fica órfão)."""
    if sys.platform != "win32" or not parent_pid:
        return
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(SYNCHRONIZE, False, parent_pid)
    if not handle:
        log.warning("não foi possível observar o processo pai %d", parent_pid)
        return

    def wait() -> None:
        kernel32.WaitForSingleObject(handle, INFINITE)
        kernel32.CloseHandle(handle)
        log.info("processo pai encerrado")
        on_exit()

    threading.Thread(target=wait, name="parent-watch", daemon=True).start()


class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _BASIC_LIMIT(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
        ("LimitFlags", ctypes.c_uint32), ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", ctypes.c_uint32),
        ("Affinity", ctypes.c_size_t), ("PriorityClass", ctypes.c_uint32), ("SchedulingClass", ctypes.c_uint32),
    ]


class _EXTENDED_LIMIT(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BASIC_LIMIT), ("IoInfo", _IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class KillOnCloseJob:
    """Job Object: quando a interface termina (mesmo à força), o Windows encerra os filhos."""

    def __init__(self) -> None:
        self._job = None
        if sys.platform != "win32":
            return
        k = ctypes.windll.kernel32
        k.CreateJobObjectW.restype = ctypes.c_void_p
        job = k.CreateJobObjectW(None, None)
        if not job:
            return
        info = _EXTENDED_LIMIT()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_BREAKAWAY_OK
        ok = k.SetInformationJobObject(ctypes.c_void_p(job), JobObjectExtendedLimitInformation,
                                       ctypes.byref(info), ctypes.sizeof(info))
        if ok:
            self._job = job

    def add(self, pid: int) -> bool:
        if not self._job:
            return False
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, False, pid)
        if not h:
            return False
        try:
            return bool(k.AssignProcessToJobObject(ctypes.c_void_p(self._job), ctypes.c_void_p(h)))
        finally:
            k.CloseHandle(ctypes.c_void_p(h))

    def close(self) -> None:
        """Fecha o Job: o Windows encerra os processos que ainda estão nele."""
        if self._job:
            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(self._job))
            self._job = None
