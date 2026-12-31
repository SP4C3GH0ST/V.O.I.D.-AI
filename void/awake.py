"""Keeps the PC from falling asleep by itself in the middle of a piece of work.

A film or a large download takes longer than most PCs wait before they sleep, and with the PC the work stops. The
screen still goes dark, and closing the lid or choosing Sleep works as always. `powercfg /requests` shows it.
"""

from __future__ import annotations

import asyncio
import ctypes
import logging
import sys
from ctypes import wintypes
from typing import Any

log = logging.getLogger(__name__)

SYSTEM_REQUIRED = 1
EXECUTION_REQUIRED = 3
"""The same for PCs that never sleep fully but put programs to rest (Modern Standby)."""
SIMPLE_REASON = 0x1


class _Reason(ctypes.Structure):
    _fields_ = [
        ("version", wintypes.ULONG),
        ("flags", wintypes.DWORD),
        ("words", wintypes.LPWSTR),
        ("room", ctypes.c_void_p * 2),  # Windows' other form of a reason is this much longer.
    ]


class Awake:
    """From `__init__` to `close()` the PC does not fall asleep by itself."""

    def __init__(self, why: str) -> None:
        self._handle: int | None = None
        if sys.platform != "win32":
            return
        k32 = self._k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.PowerCreateRequest.restype = wintypes.HANDLE
        handle = k32.PowerCreateRequest(ctypes.byref(_Reason(0, SIMPLE_REASON, f"V.O.I.D.: {why}")))
        if handle is None or handle == wintypes.HANDLE(-1).value:
            log.warning("cannot keep the PC awake (%s)", ctypes.get_last_error())
            return
        self._handle = handle
        for kind in (SYSTEM_REQUIRED, EXECUTION_REQUIRED):
            if not k32.PowerSetRequest(wintypes.HANDLE(handle), kind):
                log.info("this PC has no request of kind %d", kind)

    def close(self) -> None:
        """Closing it takes the request back."""
        handle, self._handle = self._handle, None
        if handle is not None:
            self._k32.CloseHandle(wintypes.HANDLE(handle))


def awake_for(task: asyncio.Task[Any], why: str) -> None:
    """The PC stays awake until the task has ended, however it ends."""
    held = Awake(why)
    task.add_done_callback(lambda _: held.close())
