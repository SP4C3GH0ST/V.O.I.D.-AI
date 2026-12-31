"""What this PC can carry: its graphics card, its memory and its drives."""

from __future__ import annotations

import ctypes
import os
import shutil
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

GB = 1024**3
DESKTOP_GB = 1.5
"""What Windows and the programs on the screen keep of the graphics card."""


@dataclass(frozen=True)
class Pc:
    card: str
    """The name of the largest graphics card, or "" without one that counts."""
    card_gb: float
    memory_gb: float
    processors: int


@lru_cache(maxsize=1)
def this_pc() -> Pc:
    card, size = graphics_card()
    return Pc(card, round(size, 1), round(memory_gb(), 1), os.cpu_count() or 1)


def country() -> str:
    """The two letters of the country this PC is set to, for licences that leave some out. "" when it is not known."""
    if sys.platform != "win32":
        return ""
    held = ctypes.create_unicode_buffer(16)
    got = ctypes.windll.kernel32.GetUserDefaultGeoName(held, len(held))
    return held.value.upper() if got and held.value.isalpha() and len(held.value) == 2 else ""


class _Memory(ctypes.Structure):
    _fields_ = [
        ("length", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
        ("free", ctypes.c_ulonglong), ("page_total", ctypes.c_ulonglong), ("page_free", ctypes.c_ulonglong),
        ("virtual_total", ctypes.c_ulonglong), ("virtual_free", ctypes.c_ulonglong), ("more", ctypes.c_ulonglong),
    ]  # fmt: skip


def _memory() -> tuple[int, int]:
    """All of it, and what is free, in bytes."""
    if sys.platform != "win32":
        try:
            page = os.sysconf("SC_PAGE_SIZE")
            return page * os.sysconf("SC_PHYS_PAGES"), page * os.sysconf("SC_AVPHYS_PAGES")
        except (ValueError, OSError):
            return 0, 0
    now = _Memory(length=ctypes.sizeof(_Memory))
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(now)):
        return 0, 0
    return int(now.total), int(now.free)


def memory_gb() -> float:
    return _memory()[0] / GB


def free_memory() -> int:
    return _memory()[1]


def graphics_card() -> tuple[str, float]:
    """The largest graphics card and its memory in GB. ("", 0) when none can be read."""
    if sys.platform != "win32":
        return "", 0.0
    import winreg

    cards = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    name, best = "", 0
    for number in range(16):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"{cards}\{number:04d}") as card:
                size, _ = winreg.QueryValueEx(card, "HardwareInformation.qwMemorySize")
                called, _ = winreg.QueryValueEx(card, "DriverDesc")
        except OSError:
            continue
        if isinstance(size, int) and size > best:
            name, best = str(called), size
    return name, best / GB


def graphics_memory_gb() -> float:
    return graphics_card()[1]


class _Number(ctypes.Structure):
    _fields_ = (("status", ctypes.c_ulong), ("value", ctypes.c_double))


class _Row(ctypes.Structure):
    _fields_ = (("name", ctypes.c_wchar_p), ("value", _Number))


def card_in_use_gb() -> float:
    """What Windows and all programs hold of the graphics card at this moment, by Windows' own count. 0 if unknown.

    Works for every maker's cards. A program that asks its driver is told how much it may take, not how much is free.
    """
    if sys.platform != "win32":
        return 0.0
    pdh = ctypes.WinDLL("pdh")
    query, counter = ctypes.c_void_p(), ctypes.c_void_p()
    if pdh.PdhOpenQueryW(None, None, ctypes.byref(query)) != 0:
        return 0.0
    try:
        path = "\\GPU Adapter Memory(*)\\Dedicated Usage"
        if pdh.PdhAddEnglishCounterW(query, path, None, ctypes.byref(counter)) != 0:
            return 0.0
        if pdh.PdhCollectQueryData(query) != 0:
            return 0.0
        size, count = ctypes.c_ulong(0), ctypes.c_ulong(0)
        args = (counter, 0x00000200, ctypes.byref(size), ctypes.byref(count))
        pdh.PdhGetFormattedCounterArrayW(*args, None)
        buffer = ctypes.create_string_buffer(max(size.value, 1))
        if pdh.PdhGetFormattedCounterArrayW(*args, buffer) != 0:
            return 0.0
        rows = ctypes.cast(buffer, ctypes.POINTER(_Row * count.value)).contents
        # One row for each card. The largest is the one that works.
        return max((r.value.value for r in rows if r.value.status == 0), default=0.0) / GB
    finally:
        pdh.PdhCloseQuery(query)


# Drives

_QUERY = 0x002D1400
_BUS_USB = 7


class _Query(ctypes.Structure):
    _fields_ = [("property", ctypes.c_int), ("kind", ctypes.c_int), ("more", ctypes.c_byte * 4)]


class _Device(ctypes.Structure):
    _fields_ = [
        ("version", ctypes.c_ulong), ("size", ctypes.c_ulong), ("type", ctypes.c_ubyte), ("modifier", ctypes.c_ubyte),
        ("removable", ctypes.c_ubyte), ("queueing", ctypes.c_ubyte), ("vendor", ctypes.c_ulong),
        ("product", ctypes.c_ulong), ("revision", ctypes.c_ulong), ("serial", ctypes.c_ulong), ("bus", ctypes.c_int),
    ]  # fmt: skip


class _Seek(ctypes.Structure):
    _fields_ = [("version", ctypes.c_ulong), ("size", ctypes.c_ulong), ("penalty", ctypes.c_ubyte)]


def slow(folder: Path) -> bool:
    """A drive on the USB port, or one with turning discs: a picture model takes minutes to read from it."""
    if sys.platform != "win32" or not folder.drive:
        return False
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = ctypes.c_void_p
    # No access rights are asked for, so this needs no administrator.
    handle = k32.CreateFileW(rf"\\.\{folder.drive}", 0, 3, None, 3, 0, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        return False
    try:
        got = ctypes.c_ulong()

        def ask[S: ctypes.Structure](which: int, answer: S) -> S | None:
            query = _Query(property=which, kind=0)
            size = ctypes.sizeof(answer)
            fine = k32.DeviceIoControl(
                ctypes.c_void_p(handle), _QUERY, ctypes.byref(query), ctypes.sizeof(query),
                ctypes.byref(answer), size, ctypes.byref(got), None,
            )  # fmt: skip
            return answer if fine else None

        device = ask(0, _Device())
        seek = ask(7, _Seek())
        return bool((device and device.bus == _BUS_USB) or (seek and seek.penalty))
    finally:
        k32.CloseHandle(ctypes.c_void_p(handle))


def fixed_drives() -> list[Path]:
    """The drives built into this PC or always on it. A stick or a network folder can be gone tomorrow."""
    if sys.platform != "win32":
        return []
    kind = ctypes.windll.kernel32.GetDriveTypeW
    return [Path(f"{letter}:/") for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ" if kind(f"{letter}:\\") == 3]


def volume(path: Path) -> str:
    return path.drive.casefold() if path.drive else path.anchor


def free(folder: Path) -> int:
    at = folder
    while not at.exists() and at != at.parent:
        at = at.parent
    try:
        return shutil.disk_usage(at).free
    except OSError:
        return 0
