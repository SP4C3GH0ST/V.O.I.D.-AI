"""What this PC can carry: its graphics card, its memory and its drives."""

from __future__ import annotations

import ctypes
import os
import shutil
import struct
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import psutil

GB = 1024**3
DESKTOP_GB = 1.5
"""What Windows and the programs on the screen keep of the graphics card."""
MODEL_CARD_GB = 4.0
"""Less than that is the graphics part of a processor, or too small to help."""


@dataclass(frozen=True)
class Pc:
    card: str
    """The name of the largest graphics card, or "" without one that counts."""
    card_gb: float
    memory_gb: float
    processors: int
    cards: int = 1
    """How many graphics cards are large enough for a model."""
    fast: int = 0
    """The full cores of a processor that has slower ones too. 0 when all are alike."""


@lru_cache(maxsize=1)
def this_pc() -> Pc:
    cards = graphics_cards()
    card, size = max(cards, key=lambda c: c[1], default=("", 0.0))
    many = sum(1 for _, gb in cards if gb >= MODEL_CARD_GB)
    return Pc(card, round(size, 1), round(memory_gb(), 1), os.cpu_count() or 1, max(1, many), fast_cores())


def quick_first(pc: Pc) -> bool:
    """On the processor alone, thinking before every reply takes minutes."""
    return pc.card_gb < MODEL_CARD_GB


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


def memory_to_give() -> int:
    """What Windows can still promise to programs, in bytes, with the page file. A model on the graphics card counts
    too. 0 when it is not known.
    """
    now = _Memory(length=ctypes.sizeof(_Memory))
    if sys.platform != "win32" or not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(now)):
        return 0
    return int(now.page_free)


def too_little_memory(needs_gb: float) -> str:
    """Why a model did not load, for the owner, when it was the memory. Empty when there was enough."""
    left = memory_to_give() / GB
    if not left or left > needs_gb + 1:
        return ""
    return (
        f"Windows has {left:.0f} GB left to give to programs, and it needs about {needs_gb:.0f}. "
        "Close programs that you do not need, then try again."
    )


def fast_cores() -> int:
    """How many full cores the processor has. Newer ones have small cores too, and work that is split evenly among all
    of them is only as fast as the slowest. 0 when all cores are alike, or when Windows does not say.
    """
    if sys.platform != "win32":
        return 0
    ask, size = ctypes.WinDLL("kernel32").GetLogicalProcessorInformationEx, ctypes.c_ulong(0)
    ask(0, None, ctypes.byref(size))
    held = ctypes.create_string_buffer(max(size.value, 1))
    if not ask(0, held, ctypes.byref(size)):
        return 0
    return _fastest(held.raw[: size.value])


def _fastest(told: bytes) -> int:
    """From Windows' list of cores: what it is, how long the entry is, some flags, and how fast the core is."""
    speeds: list[int] = []
    at = 0
    while at + 10 <= len(told):
        entry, length = struct.unpack_from("<II", told, at)
        if length < 10:
            return 0
        if entry == 0:
            speeds.append(told[at + 9])
        at += length
    return speeds.count(max(speeds)) if len(set(speeds)) > 1 else 0


_ENGINES = frozenset({"llama-server.exe", "ollama_llama_server.exe"})


def give_memory_back() -> None:
    """Let go of the parts of a model file that only passed through the memory on their way to the graphics card.

    Windows goes on counting them as in use by the engine, many GB, and other programs would run short. Nothing is
    lost: what the engine still needs is there again at once.
    """
    if sys.platform != "win32":
        return
    kernel, ps = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
    kernel.OpenProcess.restype = ctypes.c_void_p
    for process in psutil.process_iter(["name"]):
        if process.info["name"] not in _ENGINES:
            continue
        # The right to ask about it and to change how much memory it holds, no more.
        handle = kernel.OpenProcess(0x0400 | 0x0100, False, process.pid)
        if handle:
            ps.EmptyWorkingSet(ctypes.c_void_p(handle))
            kernel.CloseHandle(ctypes.c_void_p(handle))


def graphics_cards() -> list[tuple[str, float]]:
    """The graphics cards and their memory in GB. Empty when none can be read."""
    if sys.platform != "win32":
        return []
    import winreg

    cards = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    found: list[tuple[str, float]] = []
    for number in range(16):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"{cards}\{number:04d}") as card:
                size, _ = winreg.QueryValueEx(card, "HardwareInformation.qwMemorySize")
                called, _ = winreg.QueryValueEx(card, "DriverDesc")
        except OSError:
            continue
        if isinstance(size, int) and size > 0:
            found.append((str(called), size / GB))
    return found


def graphics_memory_gb() -> float:
    return max((gb for _, gb in graphics_cards()), default=0.0)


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
