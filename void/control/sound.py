"""Which apps use a microphone or make sound right now, as Windows reports it.

A picture of a recorder does not say whether it records, and never whether it hears anything. Windows knows both for
every app, so no app needs a check of its own.
"""

from __future__ import annotations

import contextlib
import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from void.control.windows import _process_image_name

_RENDER, _CAPTURE, _ACTIVE = 0, 1, 1
SILENT = 1e-5
"""A real microphone always has a little noise. Below this there is no signal at all."""


@dataclass(frozen=True)
class Use:
    process: str
    pid: int
    device: str
    level: float
    """0 to 1, the loudest moment while it was watched."""
    muted: bool = False

    @property
    def silent(self) -> bool:
        return self.muted or self.level < SILENT


@contextlib.contextmanager
def _com() -> Iterator[None]:
    import comtypes

    comtypes.CoInitialize()  # type: ignore[no-untyped-call]
    try:
        yield
    finally:
        comtypes.CoUninitialize()  # type: ignore[no-untyped-call]


def _uses(flow: int, listen_s: float) -> list[Use]:
    from comtypes import CLSCTX_ALL
    from pycaw.api.audioclient import IAudioClient  # noqa: F401 - registers the interfaces below
    from pycaw.api.audiopolicy import IAudioSessionControl2, IAudioSessionManager2
    from pycaw.api.endpointvolume import IAudioEndpointVolume, IAudioMeterInformation
    from pycaw.pycaw import AudioUtilities

    out: list[Use] = []
    devices = AudioUtilities.GetDeviceEnumerator().EnumAudioEndpoints(flow, 1)  # 1: plugged in and enabled
    for at in range(devices.GetCount()):
        device = devices.Item(at)
        active: list[int] = []
        with contextlib.suppress(Exception):
            manager = device.Activate(IAudioSessionManager2._iid_, CLSCTX_ALL, None)
            sessions = manager.QueryInterface(IAudioSessionManager2).GetSessionEnumerator()
            for number in range(sessions.GetCount()):
                session = sessions.GetSession(number).QueryInterface(IAudioSessionControl2)
                if session.GetState() == _ACTIVE and (pid := int(session.GetProcessId())):
                    active.append(pid)
        if not active:
            continue
        meter = device.Activate(IAudioMeterInformation._iid_, CLSCTX_ALL, None).QueryInterface(
            IAudioMeterInformation
        )
        level = float(meter.GetPeakValue())
        until = time.monotonic() + listen_s
        while time.monotonic() < until and level < SILENT:
            time.sleep(0.04)
            level = max(level, float(meter.GetPeakValue()))
        muted = False
        with contextlib.suppress(Exception):
            volume = device.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None).QueryInterface(
                IAudioEndpointVolume
            )
            muted = bool(volume.GetMute())
        out += [
            Use(_process_image_name(pid), pid, _name(device), level, muted) for pid in dict.fromkeys(active)
        ]
    return out


def _name(device: Any) -> str:
    from pycaw.pycaw import AudioUtilities

    with contextlib.suppress(Exception):
        return str(AudioUtilities.CreateDevice(device).FriendlyName or "")
    return ""


def _seen(flow: int, listen_s: float) -> list[Use]:
    """Nothing where Windows gives no answer: this is evidence, never a condition."""
    try:
        with _com():
            return _uses(flow, listen_s)
    except Exception:
        return []


def recording(listen_s: float = 0.0) -> list[Use]:
    """Apps that take sound from a microphone now. With `listen_s` a silent one is watched that long first."""
    return _seen(_CAPTURE, listen_s)


def playing() -> list[Use]:
    """Apps that hold the speakers open now and can be heard."""
    return [u for u in _seen(_RENDER, 0.0) if u.level >= SILENT]


def microphone() -> str:
    """The microphone Windows uses unless an app picks another."""
    with contextlib.suppress(Exception), _com():
        from pycaw.pycaw import AudioUtilities

        return _name(AudioUtilities.GetMicrophone())
    return ""
