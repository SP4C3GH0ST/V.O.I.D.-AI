"""Lighting on this PC. The product asks; the personal adapter does the app-specific work."""

from __future__ import annotations

from typing import cast

from void.personal.adapters import AdapterError
from void.personal.adapters import lighting as load_lighting


class LightingError(RuntimeError):
    """Safe to show the owner."""


def apply(asked: str) -> str:
    try:
        module, _app = load_lighting()
    except AdapterError as e:
        raise LightingError(str(e)) from e
    return str(module.apply(asked))


def wanted(asked: str) -> dict[str, str | None]:
    try:
        module, _app = load_lighting()
    except AdapterError as e:
        raise LightingError(str(e)) from e
    want = module.wanted(asked)
    return want if isinstance(want, dict) else {}


def live_status() -> str | None:
    try:
        module, _app = load_lighting()
    except AdapterError:
        return None
    if hasattr(module, "live_status"):
        return cast(str | None, module.live_status())
    if hasattr(module, "status"):
        return cast(str | None, module.status())
    return None


def status() -> str | None:
    try:
        module, _app = load_lighting()
    except AdapterError:
        return None
    if hasattr(module, "status"):
        return cast(str | None, module.status())
    return None
