"""Read-only inventory of this PC: CPU, RAM, GPU, disks, monitors, USB, audio, OS.

Uses Windows CIM via PowerShell (same pattern as Start-menu apps). No shell for the model.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import psutil

_PS = (
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
    "$ErrorActionPreference='SilentlyContinue'; "
    "$cpu = Get-CimInstance Win32_Processor | "
    "Select-Object Name,NumberOfCores,NumberOfLogicalProcessors,MaxClockSpeed; "
    "$ram = Get-CimInstance Win32_PhysicalMemory | Select-Object Capacity,Speed,Manufacturer,PartNumber; "
    "$cs = Get-CimInstance Win32_ComputerSystem | Select-Object Manufacturer,Model,TotalPhysicalMemory; "
    "$os = Get-CimInstance Win32_OperatingSystem | Select-Object Caption,Version,BuildNumber,OSArchitecture; "
    "$gpu = Get-CimInstance Win32_VideoController | "
    "Select-Object Name,AdapterRAM,DriverVersion,CurrentHorizontalResolution,CurrentVerticalResolution; "
    "$disk = Get-CimInstance Win32_DiskDrive | Select-Object Model,Size,MediaType,InterfaceType; "
    '$vol = Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" | '
    "Select-Object DeviceID,FileSystem,Size,FreeSpace; "
    "$mon = Get-CimInstance Win32_DesktopMonitor | Select-Object Name,ScreenWidth,ScreenHeight; "
    "$snd = Get-CimInstance Win32_SoundDevice | Select-Object Name,Status; "
    "$usb = Get-PnpDevice -PresentOnly | "
    "Where-Object { $_.InstanceId -like 'USB*' -and $_.Class -notin @('USB','HIDClass','SoftwareDevice') } "
    "| Select-Object -First 40 FriendlyName,Class,Status; "
    "$base = Get-CimInstance Win32_BaseBoard | Select-Object Manufacturer,Product; "
    "[pscustomobject]@{ cpu=$cpu; ram=$ram; system=$cs; os=$os; gpu=$gpu; disks=$disk; volumes=$vol; "
    "monitors=$mon; audio=$snd; usb=$usb; board=$base } | ConvertTo-Json -Compress -Depth 5"
)


def _system(*parts: str) -> str:
    return str(Path(os.environ.get("SYSTEMROOT", r"C:\\Windows")).joinpath(*parts))


def _env() -> dict[str, str]:
    keep = (
        "SYSTEMROOT",
        "WINDIR",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "PROGRAMDATA",
        "TEMP",
        "TMP",
        "PATH",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "SystemDrive",
        "USERNAME",
        "USERDOMAIN",
        "COMPUTERNAME",
    )
    return {k: os.environ[k] for k in keep if k in os.environ}


def _gb(n: Any) -> str:
    try:
        v = int(n)
    except (TypeError, ValueError):
        return "?"
    if v <= 0:
        return "0"
    return f"{v / (1024**3):.1f} GB"


def _list(raw: Any) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if isinstance(raw, dict):
        return [raw]
    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, dict)]
    return []


def collect() -> dict[str, Any]:
    """Structured inventory. Safe to show the owner and quote to the model."""
    done = subprocess.run(  # noqa: S603
        [_system("System32", "WindowsPowerShell", "v1.0", "powershell.exe"), "-NoProfile", "-Command", _PS],
        env=_env(),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=45,
        creationflags=subprocess.CREATE_NO_WINDOW,
        check=False,
    )
    raw = done.stdout.decode("utf-8", "replace").strip()
    data: dict[str, Any] = {}
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                data = parsed
        except json.JSONDecodeError:
            data = {}

    cpu_rows = _list(data.get("cpu"))
    ram_rows = _list(data.get("ram"))
    gpu_rows = _list(data.get("gpu"))
    disk_rows = _list(data.get("disks"))
    vol_rows = _list(data.get("volumes"))
    mon_rows = _list(data.get("monitors"))
    audio_rows = _list(data.get("audio"))
    usb_rows = _list(data.get("usb"))
    system = _list(data.get("system"))
    os_rows = _list(data.get("os"))
    board = _list(data.get("board"))

    vm = psutil.virtual_memory()
    cpu_pct = psutil.cpu_percent(interval=0.2)
    disks_live = []
    for p in psutil.disk_partitions(all=False):
        try:
            u = psutil.disk_usage(p.mountpoint)
        except (PermissionError, OSError):
            continue
        disks_live.append(
            {
                "mount": p.mountpoint,
                "fstype": p.fstype,
                "total": _gb(u.total),
                "used": _gb(u.used),
                "free": _gb(u.free),
                "percent": u.percent,
            }
        )

    cpus = [
        {
            "name": str(r.get("Name") or "").strip(),
            "cores": r.get("NumberOfCores"),
            "threads": r.get("NumberOfLogicalProcessors"),
            "max_mhz": r.get("MaxClockSpeed"),
        }
        for r in cpu_rows
    ]
    ram_modules = [
        {
            "capacity": _gb(r.get("Capacity")),
            "speed_mhz": r.get("Speed"),
            "manufacturer": str(r.get("Manufacturer") or "").strip(),
            "part": str(r.get("PartNumber") or "").strip(),
        }
        for r in ram_rows
    ]
    gpus = [
        {
            "name": str(r.get("Name") or "").strip(),
            "vram": _gb(r.get("AdapterRAM")) if r.get("AdapterRAM") else None,
            "driver": str(r.get("DriverVersion") or "").strip(),
            "resolution": (
                f"{r.get('CurrentHorizontalResolution')}x{r.get('CurrentVerticalResolution')}"
                if r.get("CurrentHorizontalResolution")
                else None
            ),
        }
        for r in gpu_rows
        if str(r.get("Name") or "").strip()
    ]
    storage = [
        {
            "model": str(r.get("Model") or "").strip(),
            "size": _gb(r.get("Size")),
            "media": str(r.get("MediaType") or "").strip(),
            "interface": str(r.get("InterfaceType") or "").strip(),
        }
        for r in disk_rows
    ]
    volumes = [
        {
            "letter": str(r.get("DeviceID") or "").strip(),
            "fs": str(r.get("FileSystem") or "").strip(),
            "size": _gb(r.get("Size")),
            "free": _gb(r.get("FreeSpace")),
        }
        for r in vol_rows
    ]
    monitors = [
        {
            "name": str(r.get("Name") or "Display").strip(),
            "width": r.get("ScreenWidth"),
            "height": r.get("ScreenHeight"),
        }
        for r in mon_rows
    ]
    audio = [
        {"name": str(r.get("Name") or "").strip(), "status": str(r.get("Status") or "").strip()}
        for r in audio_rows
    ]
    usb = [
        {
            "name": str(r.get("FriendlyName") or "").strip(),
            "class": str(r.get("Class") or "").strip(),
            "status": str(r.get("Status") or "").strip(),
        }
        for r in usb_rows
        if str(r.get("FriendlyName") or "").strip()
    ]

    sys0 = system[0] if system else {}
    os0 = os_rows[0] if os_rows else {}
    board0 = board[0] if board else {}

    return {
        "computer": {
            "manufacturer": str(sys0.get("Manufacturer") or "").strip(),
            "model": str(sys0.get("Model") or "").strip(),
            "board": f"{board0.get('Manufacturer') or ''} {board0.get('Product') or ''}".strip(),
            "name": os.environ.get("COMPUTERNAME", ""),
        },
        "os": {
            "name": str(os0.get("Caption") or "").strip(),
            "version": str(os0.get("Version") or "").strip(),
            "build": str(os0.get("BuildNumber") or "").strip(),
            "arch": str(os0.get("OSArchitecture") or "").strip(),
        },
        "cpu": cpus,
        "cpu_load_percent": cpu_pct,
        "memory": {
            "total": _gb(vm.total),
            "available": _gb(vm.available),
            "used_percent": vm.percent,
            "modules": ram_modules,
        },
        "gpu": gpus,
        "storage": storage,
        "volumes": volumes or disks_live,
        "monitors": monitors,
        "audio": audio,
        "usb": usb,
    }


def summary(data: dict[str, Any] | None = None) -> str:
    """Plain-text briefing the model can quote (no invention needed)."""
    inv = data or collect()
    lines: list[str] = []
    comp = inv.get("computer") or {}
    os_ = inv.get("os") or {}
    lines.append(
        f"Computer: {comp.get('manufacturer')} {comp.get('model')} ({comp.get('name')})"
        + (f" — board {comp.get('board')}" if comp.get("board") else "")
    )
    lines.append(f"OS: {os_.get('name')} {os_.get('arch')} (build {os_.get('build')})")
    for c in inv.get("cpu") or []:
        lines.append(
            f"CPU: {c.get('name')} — {c.get('cores')} cores / {c.get('threads')} threads"
            + (f", up to {c.get('max_mhz')} MHz" if c.get("max_mhz") else "")
        )
    lines.append(f"CPU load now: {inv.get('cpu_load_percent')}%")
    mem = inv.get("memory") or {}
    lines.append(
        f"RAM: {mem.get('total')} total, {mem.get('available')} free ({mem.get('used_percent')}% used)"
    )
    for m in mem.get("modules") or []:
        lines.append(
            f"  Module: {m.get('capacity')} @ {m.get('speed_mhz')} MHz ({m.get('manufacturer')} {m.get('part')})"
        )
    for g in inv.get("gpu") or []:
        lines.append(
            f"GPU: {g.get('name')}"
            + (f", VRAM {g.get('vram')}" if g.get("vram") else "")
            + (f", driver {g.get('driver')}" if g.get("driver") else "")
            + (f", {g.get('resolution')}" if g.get("resolution") else "")
        )
    for d in inv.get("storage") or []:
        lines.append(f"Disk: {d.get('model')} — {d.get('size')} ({d.get('media')} {d.get('interface')})")
    for v in inv.get("volumes") or []:
        if "letter" in v:
            lines.append(f"Volume {v.get('letter')}: {v.get('size')} ({v.get('free')} free, {v.get('fs')})")
        else:
            lines.append(
                f"Volume {v.get('mount')}: {v.get('total')} ({v.get('free')} free, {v.get('percent')}% used)"
            )
    for m in inv.get("monitors") or []:
        lines.append(f"Monitor: {m.get('name')} {m.get('width')}x{m.get('height')}")
    for a in inv.get("audio") or []:
        lines.append(f"Audio: {a.get('name')} ({a.get('status')})")
    usb = inv.get("usb") or []
    if usb:
        lines.append(f"USB / attached devices ({len(usb)}):")
        for u in usb[:30]:
            lines.append(f"  - {u.get('name')} [{u.get('class')}]")
    else:
        lines.append("USB / attached devices: none reported (or query empty).")
    # Drop empty noise lines
    return "\n".join(ln for ln in lines if not re.search(r":\s*(\?\s*)?$", ln) and "None" not in ln[:40])
