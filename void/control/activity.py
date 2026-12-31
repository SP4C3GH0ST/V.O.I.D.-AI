"""What the PC is busy with: which apps use the GPU, whether a game fills the screen, whether the owner is in a call.

Read-only. Process names and numbers only: no command lines, window titles or contents.
"""

from __future__ import annotations

import ctypes
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psutil

from void.settings import get_settings

if sys.platform == "win32":
    import winreg

_ROOT = Path(__file__).resolve().parents[2]
# Local models are V.O.I.D.'s own work, and the compositor draws everyone's windows.
_NOT_OTHERS = {
    "ollama.exe",
    "ollama app.exe",
    "llama-server.exe",
    "ollama_llama_server.exe",
    "electron.exe",
    "dwm.exe",
    "system",
}
_PID = re.compile(r"pid_(\d+)_")
_PDH_FMT_DOUBLE = 0x200
_PDH_MORE_DATA = 0x800007D2
_MIC_KEY = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
FULL_SCREEN_GAME = 3
PRESENTING = 4
WORTH_THE_CARD = 700 * 1024**2
"""A game or a renderer holds more of the graphics card's memory than this. A moving wallpaper or a web page draws just
as busily, but it needs hardly any, so a model beside it stays where it is."""


class _Value(ctypes.Structure):
    _fields_ = (("status", ctypes.c_ulong), ("value", ctypes.c_double))


class _Item(ctypes.Structure):
    _fields_ = (("name", ctypes.c_wchar_p), ("value", _Value))


class GpuMeter:
    """GPU use per process in percent, from Windows' own counters. Each reading covers the time since the last."""

    def __init__(self) -> None:
        self._pdh = ctypes.WinDLL("pdh")
        self._query, self._counter, self._memory = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
        self._ok = self._pdh.PdhOpenQueryW(None, None, ctypes.byref(self._query)) == 0 and self._add(
            "\\GPU Engine(*)\\Utilization Percentage", self._counter
        )
        self._weighs = self._ok and self._add("\\GPU Process Memory(*)\\Dedicated Usage", self._memory)
        self.held: dict[int, float] | None = None
        """Bytes of the graphics card's own memory per process, at the last reading. None: Windows does not tell."""
        if self._ok:
            self._pdh.PdhCollectQueryData(self._query)

    def _add(self, path: str, counter: ctypes.c_void_p) -> bool:
        return bool(self._pdh.PdhAddEnglishCounterW(self._query, path, None, ctypes.byref(counter)) == 0)

    def read(self) -> dict[int, float]:
        self.held = None
        if not self._ok or self._pdh.PdhCollectQueryData(self._query) != 0:
            return {}
        used: dict[int, float] = {}
        for pid, percent in self._each(self._counter):
            # A process is as busy as its busiest engine: drawing, video or compute.
            used[pid] = max(used.get(pid, 0.0), percent)
        if self._weighs:
            held: dict[int, float] = {}
            for pid, size in self._each(self._memory):
                held[pid] = held.get(pid, 0.0) + size
            self.held = held or None
        return used

    def _each(self, counter: ctypes.c_void_p) -> list[tuple[int, float]]:
        size, count = ctypes.c_ulong(0), ctypes.c_ulong(0)
        ask = self._pdh.PdhGetFormattedCounterArrayW
        args = (counter, _PDH_FMT_DOUBLE, ctypes.byref(size), ctypes.byref(count))
        if ask(*args, None) & 0xFFFFFFFF != _PDH_MORE_DATA:
            return []
        buffer = ctypes.create_string_buffer(size.value)
        if ask(*args, buffer) != 0:
            return []
        items = ctypes.cast(buffer, ctypes.POINTER(_Item * count.value)).contents
        return [
            (int(found[1]), item.value.value)
            for item in items
            if item.value.status == 0 and (found := _PID.search(item.name or ""))
        ]

    def close(self) -> None:
        if self._ok:
            self._pdh.PdhCloseQuery(self._query)
            self._ok = False


def _is_own(process: psutil.Process) -> bool:
    try:
        if process.pid == os.getpid() or process.name().lower() in _NOT_OTHERS:
            return True
        # The picture engine is a program of its own, but it paints for V.O.I.D.
        return not {_ROOT, get_settings().data_dir / "engines"}.isdisjoint(Path(process.exe()).parents)
    except (psutil.Error, OSError):
        return False


def others(used: dict[int, float], held: dict[int, float] | None = None) -> tuple[str | None, float]:
    """The app, other than V.O.I.D., that uses the GPU most. With `held`, only one that needs the card's memory too."""
    for pid, percent in sorted(used.items(), key=lambda kv: -kv[1]):
        if percent < 1:
            break
        if held is not None and held.get(pid, 0.0) < WORTH_THE_CARD:
            continue
        try:
            process = psutil.Process(pid)
            if not _is_own(process):
                return process.name(), percent
        except psutil.Error:
            continue
    return None, 0.0


def shell_state() -> int:
    """Windows' view of what the owner is doing: 3 is a full-screen game, 4 a presentation, 5 nothing special."""
    state = ctypes.c_int(0)
    return state.value if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) == 0 else 0


def locked() -> bool:
    desktop = ctypes.windll.user32.OpenInputDesktop(0, False, 0x0001)
    if not desktop:
        return True
    ctypes.windll.user32.CloseDesktop(desktop)
    return False


def in_a_call() -> bool:
    """Whether another app is using the microphone right now."""
    own = {
        str(Path(p)).replace("\\", "#").lower()
        for p in (sys.executable, getattr(sys, "_base_executable", ""))
    }

    def busy(path: str) -> bool:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                names = [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
        except OSError:
            return False
        for name in names:
            if name == "NonPackaged":
                if busy(f"{path}\\{name}"):
                    return True
                continue
            if name.lower() in own:
                continue
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{path}\\{name}") as app:
                    began = winreg.QueryValueEx(app, "LastUsedTimeStart")[0]
                    if began and winreg.QueryValueEx(app, "LastUsedTimeStop")[0] == 0:
                        return True
            except OSError:
                continue
        return False

    return busy(_MIC_KEY)


@dataclass
class LoadWatch:
    """Decides when the GPU belongs to something else. Slow to change its mind, so a short peak changes nothing."""

    busy_percent: float = 35.0
    free_percent: float = 15.0
    after_s: float = 8.0
    until_s: float = 45.0
    busy: bool = False
    app: str | None = None
    _since: float | None = None

    def update(self, app: str | None, percent: float, full_screen_game: bool, now: float) -> bool:
        if self.busy:
            wants_change = percent < self.free_percent and not full_screen_game
            wait = self.until_s
            if app is not None and percent >= self.busy_percent:
                self.app = app
        else:
            wants_change = percent >= self.busy_percent or full_screen_game
            wait = self.after_s
            if wants_change:
                self.app = app
        if not wants_change:
            self._since = None
        elif self._since is None:
            self._since = now
        elif now - self._since >= wait:
            self.busy, self._since = not self.busy, None
            if not self.busy:
                self.app = None
        return self.busy


def running_apps(limit: int = 20) -> list[dict[str, Any]]:
    """The heaviest programs right now: name, memory, processor and GPU use."""
    meter = GpuMeter()
    processes = []
    for process in psutil.process_iter(["name"]):
        try:
            process.cpu_percent(None)
            processes.append(process)
        except psutil.Error:
            continue
    time.sleep(0.6)
    gpu = meter.read()
    meter.close()
    apps: dict[str, dict[str, Any]] = {}
    cores = psutil.cpu_count() or 1
    for process in processes:
        try:
            name = process.info["name"] or "?"
            if process.pid == 0 or name == "System Idle Process":
                continue
            row = apps.setdefault(name, {"name": name, "memory_mb": 0.0, "cpu": 0.0, "gpu": 0.0, "count": 0})
            row["memory_mb"] += process.memory_info().rss / 1e6
            row["cpu"] += process.cpu_percent(None) / cores
            row["gpu"] = max(row["gpu"], gpu.get(process.pid, 0.0))
            row["count"] += 1
        except psutil.Error:
            continue
    ranked = sorted(apps.values(), key=lambda a: -(a["cpu"] * 40 + a["gpu"] * 40 + a["memory_mb"]))
    return [{k: round(v) if isinstance(v, float) else v for k, v in a.items()} for a in ranked[:limit]]
