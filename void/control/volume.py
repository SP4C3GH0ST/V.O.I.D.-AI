"""Windows master volume. Reads and sets the default speakers; does not touch any app's own slider."""

from __future__ import annotations

from typing import Any


class VolumeError(RuntimeError):
    """Safe to show the owner."""


def _endpoint() -> Any:
    from pycaw.pycaw import AudioUtilities

    speakers = AudioUtilities.GetSpeakers()
    endpoint = getattr(speakers, "EndpointVolume", None)
    if endpoint is None:
        raise VolumeError("Windows did not give access to the speaker volume")
    return endpoint


def status() -> tuple[int, bool]:
    """Current volume 0-100 and whether the speakers are muted."""
    endpoint = _endpoint()
    return round(float(endpoint.GetMasterVolumeLevelScalar()) * 100), bool(endpoint.GetMute())


def set_level(percent: int) -> tuple[int, bool]:
    level = max(0, min(100, int(percent)))
    endpoint = _endpoint()
    endpoint.SetMasterVolumeLevelScalar(level / 100, None)
    if level > 0 and endpoint.GetMute():
        endpoint.SetMute(0, None)
    return status()


def change(delta: int) -> tuple[int, bool]:
    now, _muted = status()
    return set_level(now + int(delta))


def set_mute(muted: bool) -> tuple[int, bool]:
    _endpoint().SetMute(1 if muted else 0, None)
    return status()
