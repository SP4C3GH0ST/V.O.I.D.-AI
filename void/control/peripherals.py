"""Basic PC peripherals every computer has: displays, speakers, and the microphone.

Brightness uses the monitor's own DDC/CI control, so one screen can change without touching the others.
Each change stores the previous value so `revert` can put it back.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from void.control import volume

_VCP_BRIGHTNESS = 0x10
_UNDO_NAME = "peripheral-undo.json"


class PeripheralError(RuntimeError):
    """Safe to show the owner."""


@dataclass(frozen=True)
class Monitor:
    device: str
    hardware_id: str
    name: str
    width: int
    height: int
    primary: bool
    portrait: bool
    brightness: int | None
    brightness_max: int | None
    controllable: bool

    @property
    def brightness_percent(self) -> int | None:
        if self.brightness is None or not self.brightness_max:
            return None
        return round(100 * self.brightness / self.brightness_max)


def _data_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "VOID"


def _undo_path() -> Path:
    folder = _data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    return folder / _UNDO_NAME


def _save_undo(payload: dict[str, Any]) -> None:
    _undo_path().write_text(json.dumps(payload), encoding="utf-8")


def _load_undo() -> dict[str, Any] | None:
    path = _undo_path()
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _friendly_names() -> dict[str, str]:
    """Map hardware id (ABC1234) to a readable monitor name."""
    if os.name != "nt":
        return {}
    script = (
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
        "Get-CimInstance -Namespace root\\wmi -ClassName WmiMonitorID -ErrorAction SilentlyContinue | "
        "ForEach-Object { "
        "$name = -join ($_.UserFriendlyName | Where-Object { $_ -ne 0 } | ForEach-Object { [char]$_ }); "
        "$maker = -join ($_.ManufacturerName | Where-Object { $_ -ne 0 } | ForEach-Object { [char]$_ }); "
        "'{0}|{1}|{2}' -f $_.InstanceName, $maker, $name }"
    )
    try:
        done = subprocess.run(  # noqa: S603
            [
                str(
                    Path(os.environ.get("SYSTEMROOT", r"C:\Windows"))
                    / "System32"
                    / "WindowsPowerShell"
                    / "v1.0"
                    / "powershell.exe"
                ),
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                script,
            ],
            capture_output=True,
            text=True,
            timeout=12,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {}
    brands = {"GBT": "Gigabyte", "SAM": "Samsung", "DEL": "Dell", "GSM": "LG", "ACI": "ASUS", "HWP": "HP"}
    found: dict[str, str] = {}
    for line in (done.stdout or "").splitlines():
        parts = line.strip().split("|")
        if len(parts) != 3:
            continue
        instance, maker, friendly = parts
        bits = instance.split("\\")
        hardware = bits[1].strip().upper() if len(bits) > 1 else ""
        if not hardware:
            continue
        brand = brands.get(maker.strip().upper(), maker.strip())
        label = friendly.strip() or hardware
        if brand and brand.casefold() not in label.casefold():
            label = f"{brand} {label}".strip()
        found[hardware] = label
    return found


def _hardware_id(device_id: str) -> str:
    # MONITOR\ABC1234\{guid}\0003
    parts = device_id.replace("/", "\\").split("\\")
    if len(parts) >= 2 and parts[0].upper() == "MONITOR":
        return parts[1].upper()
    return ""


def list_monitors() -> list[Monitor]:
    if os.name != "nt":
        raise PeripheralError("monitor brightness control is only available on Windows")
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    dxva2 = ctypes.WinDLL("dxva2", use_last_error=True)

    class RECT(ctypes.Structure):
        _fields_ = [
            ("left", wintypes.LONG),
            ("top", wintypes.LONG),
            ("right", wintypes.LONG),
            ("bottom", wintypes.LONG),
        ]

    class MONITORINFOEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", RECT),
            ("rcWork", RECT),
            ("dwFlags", wintypes.DWORD),
            ("szDevice", wintypes.WCHAR * 32),
        ]

    class PHYSICAL_MONITOR(ctypes.Structure):
        _fields_ = [
            ("hPhysicalMonitor", wintypes.HANDLE),
            ("szPhysicalMonitorDescription", wintypes.WCHAR * 128),
        ]

    class DISPLAY_DEVICEW(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("DeviceName", wintypes.WCHAR * 32),
            ("DeviceString", wintypes.WCHAR * 128),
            ("StateFlags", wintypes.DWORD),
            ("DeviceID", wintypes.WCHAR * 128),
            ("DeviceKey", wintypes.WCHAR * 128),
        ]

    enum_proc = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(RECT), wintypes.LPARAM
    )
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFOEXW)]
    user32.GetMonitorInfoW.restype = wintypes.BOOL
    user32.EnumDisplayDevicesW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.POINTER(DISPLAY_DEVICEW),
        wintypes.DWORD,
    ]
    user32.EnumDisplayDevicesW.restype = wintypes.BOOL
    dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR.argtypes = [
        wintypes.HMONITOR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR.restype = wintypes.BOOL
    dxva2.GetPhysicalMonitorsFromHMONITOR.argtypes = [
        wintypes.HMONITOR,
        wintypes.DWORD,
        ctypes.POINTER(PHYSICAL_MONITOR),
    ]
    dxva2.GetPhysicalMonitorsFromHMONITOR.restype = wintypes.BOOL
    dxva2.GetVCPFeatureAndVCPFeatureReply.argtypes = [
        wintypes.HANDLE,
        wintypes.BYTE,
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD),
    ]
    dxva2.GetVCPFeatureAndVCPFeatureReply.restype = wintypes.BOOL
    dxva2.DestroyPhysicalMonitors.argtypes = [wintypes.DWORD, ctypes.POINTER(PHYSICAL_MONITOR)]
    dxva2.DestroyPhysicalMonitors.restype = wintypes.BOOL

    names = _friendly_names()
    found: list[Monitor] = []

    def _read(handle: wintypes.HANDLE) -> tuple[int | None, int | None, bool]:
        current = wintypes.DWORD()
        maximum = wintypes.DWORD()
        ok = dxva2.GetVCPFeatureAndVCPFeatureReply(
            handle, _VCP_BRIGHTNESS, None, ctypes.byref(current), ctypes.byref(maximum)
        )
        if not ok or maximum.value <= 0:
            return None, None, False
        return int(current.value), int(maximum.value), True

    def callback(hmon: int, _hdc: int, _rect: Any, _data: int) -> bool:
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if not user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            return True
        device = DISPLAY_DEVICEW()
        device.cb = ctypes.sizeof(DISPLAY_DEVICEW)
        user32.EnumDisplayDevicesW(info.szDevice, 0, ctypes.byref(device), 0)
        hardware = _hardware_id(device.DeviceID)
        width = int(info.rcMonitor.right - info.rcMonitor.left)
        height = int(info.rcMonitor.bottom - info.rcMonitor.top)
        brightness = maximum = None
        controllable = False
        count = wintypes.DWORD()
        if dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR(hmon, ctypes.byref(count)) and count.value:
            array = (PHYSICAL_MONITOR * count.value)()
            if dxva2.GetPhysicalMonitorsFromHMONITOR(hmon, count.value, array):
                try:
                    brightness, maximum, controllable = _read(array[0].hPhysicalMonitor)
                finally:
                    dxva2.DestroyPhysicalMonitors(count.value, array)
        label = names.get(hardware) or device.DeviceString or hardware or info.szDevice
        found.append(
            Monitor(
                device=info.szDevice,
                hardware_id=hardware,
                name=label,
                width=width,
                height=height,
                primary=bool(info.dwFlags & 1),
                portrait=height > width,
                brightness=brightness,
                brightness_max=maximum,
                controllable=controllable,
            )
        )
        return True

    user32.EnumDisplayMonitors(None, None, enum_proc(callback), 0)
    if not found:
        raise PeripheralError("Windows did not report any monitors")
    return found


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.casefold()).strip()


def pick_monitor(query: str, monitors: list[Monitor] | None = None) -> Monitor:
    """Choose one monitor from the owner's words. Never guesses between two matches."""
    screens = monitors if monitors is not None else list_monitors()
    asked = _norm(query)
    if not asked:
        raise PeripheralError("say which monitor by name, or say primary, second, or third")

    def hits(pred: Callable[[Monitor], bool]) -> list[Monitor]:
        return [m for m in screens if pred(m)]

    chosen: list[Monitor] = []
    if re.search(r"\b(all|every|each)\b.{0,20}\b(monitor|screen|display)s?\b|\bentire system\b", asked):
        raise PeripheralError(
            "name one monitor. Changing every screen at once is not done unless you say each name."
        )
    alias_id = _alias_match(asked, screens)
    named = _named_screens(asked, screens)
    if alias_id:
        chosen = hits(lambda m: m.hardware_id == alias_id or _norm(m.name) == _norm(alias_id))
    elif named:
        chosen = named
    elif re.search(r"\b(ultrawide|ultra wide|primary|main)\b", asked) or re.search(
        r"\b(monitor|screen|display)\s*(1|one)\b|\bfirst monitor\b", asked
    ):
        chosen = hits(lambda m: m.primary or m.width >= 3000)
    elif re.search(r"\b(tv|television)\b", asked) or re.search(
        r"\b(monitor|screen|display)\s*(3|three)\b|\bthird monitor\b", asked
    ):
        chosen = hits(lambda m: (not m.primary and not m.portrait) or "tv" in m.name.casefold())
    elif re.search(r"\b(vertical|portrait|second|monitor\s*2|screen\s*2|display\s*2)\b", asked):
        chosen = hits(lambda m: m.portrait)
        if not chosen and len(screens) >= 2:
            chosen = [screens[1]]
    else:
        chosen = hits(lambda m: asked in _norm(m.name) or asked in m.hardware_id.casefold())

    # Unique by hardware id.
    uniq: list[Monitor] = []
    seen: set[str] = set()
    for mon in chosen:
        key = mon.hardware_id or mon.device
        if key not in seen:
            seen.add(key)
            uniq.append(mon)
    if len(uniq) == 1:
        return uniq[0]
    listing = "; ".join(_describe(m) for m in screens)
    if not uniq:
        raise PeripheralError(f"no monitor matched that description. Connected screens: {listing}")
    raise PeripheralError(f"that description matches more than one screen. Connected screens: {listing}")


def _alias_match(asked: str, screens: list[Monitor]) -> str | None:
    try:
        from void.personal.profile import monitor_aliases

        aliases = monitor_aliases()
    except Exception:
        aliases = {}
    for name, target in aliases.items():
        if name and re.search(rf"\b{re.escape(name)}\b", asked):
            return target
    return None


def _named_screens(asked: str, screens: list[Monitor]) -> list[Monitor]:
    found: list[Monitor] = []
    for mon in screens:
        words = [w for w in re.findall(r"[a-z0-9]+", mon.name.casefold()) if len(w) >= 4]
        if mon.hardware_id.casefold() in asked or any(
            re.search(rf"\b{re.escape(w)}\b", asked) for w in words
        ):
            found.append(mon)
    return found


def _describe(mon: Monitor) -> str:
    place = "primary" if mon.primary else ("vertical" if mon.portrait else "side")
    if mon.brightness_percent is None:
        bright = "brightness not available"
    else:
        bright = f"brightness {mon.brightness_percent}%"
    return f"{mon.name} ({place}, {mon.width}x{mon.height}, {bright})"


def _open_handle(device: str) -> Any:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    dxva2 = ctypes.WinDLL("dxva2", use_last_error=True)

    class RECT(ctypes.Structure):
        _fields_ = [
            ("left", wintypes.LONG),
            ("top", wintypes.LONG),
            ("right", wintypes.LONG),
            ("bottom", wintypes.LONG),
        ]

    class MONITORINFOEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", RECT),
            ("rcWork", RECT),
            ("dwFlags", wintypes.DWORD),
            ("szDevice", wintypes.WCHAR * 32),
        ]

    class PHYSICAL_MONITOR(ctypes.Structure):
        _fields_ = [
            ("hPhysicalMonitor", wintypes.HANDLE),
            ("szPhysicalMonitorDescription", wintypes.WCHAR * 128),
        ]

    enum_proc = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(RECT), wintypes.LPARAM
    )
    found: dict[str, int] = {}

    def callback(hmon: int, _hdc: int, _rect: Any, _data: int) -> bool:
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(info)) and info.szDevice == device:
            found["h"] = hmon
        return True

    user32.EnumDisplayMonitors(None, None, enum_proc(callback), 0)
    if "h" not in found:
        raise PeripheralError("that monitor is no longer connected")
    count = wintypes.DWORD()
    if not dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR(found["h"], ctypes.byref(count)) or not count.value:
        raise PeripheralError("Windows could not open that monitor for brightness control")
    array = (PHYSICAL_MONITOR * count.value)()
    if not dxva2.GetPhysicalMonitorsFromHMONITOR(found["h"], count.value, array):
        raise PeripheralError("Windows could not open that monitor for brightness control")
    return dxva2, array, count.value


def _read_raw(dxva2: Any, handle: Any) -> tuple[int, int]:
    import ctypes
    from ctypes import wintypes

    current = wintypes.DWORD()
    maximum = wintypes.DWORD()
    ok = dxva2.GetVCPFeatureAndVCPFeatureReply(
        handle, _VCP_BRIGHTNESS, None, ctypes.byref(current), ctypes.byref(maximum)
    )
    if not ok or maximum.value <= 0:
        raise PeripheralError("this monitor did not report its brightness")
    return int(current.value), int(maximum.value)


def _set_raw(dxva2: Any, handle: Any, value: int) -> None:
    from ctypes import wintypes

    dxva2.SetVCPFeature.argtypes = [wintypes.HANDLE, wintypes.BYTE, wintypes.DWORD]
    dxva2.SetVCPFeature.restype = wintypes.BOOL
    if not dxva2.SetVCPFeature(handle, _VCP_BRIGHTNESS, int(value)):
        raise PeripheralError("the monitor refused the brightness change")


def set_brightness(query: str, *, percent: int | None = None, delta: int | None = None) -> str:
    """Set one monitor's brightness and confirm by reading it back."""
    mon = pick_monitor(query)
    if not mon.controllable or mon.brightness is None or not mon.brightness_max:
        raise PeripheralError(f"{mon.name} does not let Windows change its brightness")
    before_pct = mon.brightness_percent if mon.brightness_percent is not None else 0
    if percent is not None:
        target_pct = max(0, min(100, int(percent)))
    else:
        step = 10 if delta is None else int(delta)
        target_pct = max(0, min(100, before_pct + step))
    if target_pct == before_pct:
        if (delta is None or delta > 0) and before_pct >= 100 and percent is None:
            return (
                f"{mon.name} is already at the highest brightness it allows (100%). "
                "The other screens were not changed. Say revert brightness if you want the previous level back later."
            )
        return f"{mon.name} is already at {before_pct}%. The other screens were not changed."

    dxva2, array, count = _open_handle(mon.device)
    try:
        handle = array[0].hPhysicalMonitor
        before_raw, maximum = _read_raw(dxva2, handle)
        target_raw = max(0, min(maximum, round(target_pct * maximum / 100)))
        _save_undo(
            {
                "kind": "brightness",
                "device": mon.device,
                "hardware_id": mon.hardware_id,
                "name": mon.name,
                "before_raw": before_raw,
                "maximum": maximum,
            }
        )
        _set_raw(dxva2, handle, target_raw)
        time.sleep(0.35)
        after_raw, after_max = _read_raw(dxva2, handle)
    finally:
        dxva2.DestroyPhysicalMonitors(count, array)
    after_pct = round(100 * after_raw / after_max) if after_max else after_raw
    if abs(after_pct - target_pct) > 2 and after_raw != target_raw:
        raise PeripheralError(
            f"asked {mon.name} for {target_pct}% but it read back {after_pct}%. Say revert brightness to undo."
        )
    direction = "raised" if after_pct > before_pct else "lowered"
    return (
        f"{direction.capitalize()} {mon.name} brightness from {before_pct}% to {after_pct}%. "
        "Only that monitor was changed. Say revert brightness to put it back."
    )


def _mic_endpoint() -> Any:
    from ctypes import POINTER, cast

    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

    mic = AudioUtilities.GetMicrophone()
    if mic is None:
        raise PeripheralError("Windows did not find a microphone")
    interface = mic.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(interface, POINTER(IAudioEndpointVolume))


def microphone_status() -> tuple[int, bool]:
    endpoint = _mic_endpoint()
    return round(float(endpoint.GetMasterVolumeLevelScalar()) * 100), bool(endpoint.GetMute())


def set_microphone(*, percent: int | None = None, mute: bool | None = None, delta: int | None = None) -> str:
    before_level, before_mute = microphone_status()
    endpoint = _mic_endpoint()
    _save_undo({"kind": "microphone", "before_level": before_level, "before_mute": before_mute})
    if mute is not None and percent is None and delta is None:
        endpoint.SetMute(1 if mute else 0, None)
    else:
        if percent is not None:
            level = max(0, min(100, int(percent)))
        else:
            level = max(0, min(100, before_level + (10 if delta is None else int(delta))))
        endpoint.SetMasterVolumeLevelScalar(level / 100, None)
        if mute is not None:
            endpoint.SetMute(1 if mute else 0, None)
        elif level > 0 and before_mute:
            endpoint.SetMute(0, None)
    level, muted = microphone_status()
    state = "muted" if muted else f"{level}%"
    return f"Microphone is now {state}. Say revert to put the previous microphone setting back."


def remember_volume() -> None:
    level, muted = volume.status()
    _save_undo({"kind": "volume", "before_level": level, "before_mute": muted})


def revert() -> str:
    saved = _load_undo()
    if not saved:
        raise PeripheralError("there is no brightness, volume, or microphone change to undo")
    kind = str(saved.get("kind") or "")
    if kind == "brightness":
        device = str(saved.get("device") or "")
        name = str(saved.get("name") or "the monitor")
        before_raw = int(saved["before_raw"])
        dxva2, array, count = _open_handle(device)
        try:
            handle = array[0].hPhysicalMonitor
            _set_raw(dxva2, handle, before_raw)
            time.sleep(0.35)
            after_raw, maximum = _read_raw(dxva2, handle)
        finally:
            dxva2.DestroyPhysicalMonitors(count, array)
        pct = round(100 * after_raw / maximum) if maximum else after_raw
        _undo_path().unlink(missing_ok=True)
        return f"Put {name} brightness back to {pct}%."
    if kind == "volume":
        volume.set_level(int(saved["before_level"]))
        volume.set_mute(bool(saved["before_mute"]))
        level, muted = volume.status()
        _undo_path().unlink(missing_ok=True)
        state = "muted" if muted else f"{level}%"
        return f"Put the speakers back to {state}."
    if kind == "microphone":
        endpoint = _mic_endpoint()
        endpoint.SetMasterVolumeLevelScalar(int(saved["before_level"]) / 100, None)
        endpoint.SetMute(1 if saved.get("before_mute") else 0, None)
        level, muted = microphone_status()
        _undo_path().unlink(missing_ok=True)
        state = "muted" if muted else f"{level}%"
        return f"Put the microphone back to {state}."
    raise PeripheralError("the saved change could not be undone")


def snapshot() -> str:
    """Plain status of screens, speakers, and microphone."""
    lines = ["Screens:"]
    for mon in list_monitors():
        lines.append(f"- {_describe(mon)}")
    try:
        level, muted = volume.status()
        lines.append("Speakers: muted" if muted else f"Speakers: {level}%")
    except Exception:
        lines.append("Speakers: Windows did not report the volume")
    try:
        level, muted = microphone_status()
        lines.append("Microphone: muted" if muted else f"Microphone: {level}%")
    except Exception:
        lines.append("Microphone: Windows did not report the microphone")
    saved = _load_undo()
    if saved:
        lines.append(f"Last change that can be reverted: {saved.get('kind')}.")
    lines.append(
        "Permissions used: read the connected screens, and change brightness, speaker volume, or the microphone "
        "only when you ask. VOID does not change any other screen."
    )
    return "\n".join(lines)


def request_from_text(text: str) -> dict[str, Any]:
    """Turn the owner's words into a brightness request."""
    asked = text.casefold()
    percent = None
    match = re.search(r"\b(\d{1,3})\s*%", asked)
    if match:
        percent = max(0, min(100, int(match.group(1))))
    delta = None
    if percent is None:
        if re.search(r"\b(lower|decrease|reduce|dim|dimmer|down)\b", asked):
            delta = -10
        else:
            delta = 10
    return {"target": text, "percent": percent, "delta": delta}
