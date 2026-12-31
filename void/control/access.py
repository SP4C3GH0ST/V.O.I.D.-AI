"""Owner-controlled app access: grants live in LocalAppData and are managed on the Permissions tab.

Default is deny. VOID may open an installed app only when it appears here as granted.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

_LOCK = threading.Lock()


def _path() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "VOID"
    root.mkdir(parents=True, exist_ok=True)
    return root / "access-grants.json"


_DEFAULT_POLICY = {
    "require_grant": True,
    "focus_only_when_asked": True,
    "never_interrupt_fullscreen": True,
}


def _normalize_policy(raw: object) -> dict[str, bool]:
    policy = raw if isinstance(raw, dict) else {}
    return {
        "require_grant": policy.get("require_grant", True) is not False,
        "focus_only_when_asked": policy.get("focus_only_when_asked", True) is not False,
        "never_interrupt_fullscreen": policy.get("never_interrupt_fullscreen", True) is not False,
    }


def _load() -> dict[str, Any]:
    path = _path()
    if not path.is_file():
        return {"apps": {}, "policy": dict(_DEFAULT_POLICY)}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"apps": {}, "policy": dict(_DEFAULT_POLICY)}
    if not isinstance(data, dict):
        return {"apps": {}, "policy": dict(_DEFAULT_POLICY)}
    apps = data.get("apps") if isinstance(data.get("apps"), dict) else {}
    return {"apps": apps, "policy": _normalize_policy(data.get("policy"))}


def _save(data: dict[str, Any]) -> None:
    path = _path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(path)


def policy() -> dict[str, bool]:
    with _LOCK:
        return dict(_load()["policy"])


def set_policy(**kwargs: bool) -> dict[str, bool]:
    with _LOCK:
        data = _load()
        for key in ("require_grant", "focus_only_when_asked", "never_interrupt_fullscreen"):
            if key in kwargs:
                data["policy"][key] = bool(kwargs[key])
        _save(data)
        return dict(data["policy"])


def list_grants() -> list[dict[str, Any]]:
    with _LOCK:
        apps = _load()["apps"]
    out = []
    for name, meta in sorted(apps.items(), key=lambda x: x[0].casefold()):
        if not isinstance(meta, dict):
            continue
        out.append(
            {
                "app": name,
                "forever": bool(meta.get("forever", True)),
                "granted_at": float(meta.get("granted_at") or 0),
            }
        )
    return out


def is_granted(app_name: str) -> bool:
    key = app_name.strip()
    if not key:
        return False
    with _LOCK:
        apps = _load()["apps"]
        meta = apps.get(key) or next(
            (v for k, v in apps.items() if k.casefold() == key.casefold() and isinstance(v, dict)),
            None,
        )
    return bool(isinstance(meta, dict) and meta.get("forever", True))


def grant(app_name: str, *, forever: bool = True) -> dict[str, Any]:
    key = app_name.strip()[:120]
    if not key:
        raise ValueError("app name required")
    with _LOCK:
        data = _load()
        data["apps"][key] = {"forever": bool(forever), "granted_at": time.time()}
        _save(data)
        meta = data["apps"][key]
    return {"app": key, "forever": bool(forever), "granted_at": float(meta["granted_at"])}


def revoke(app_name: str) -> bool:
    key = app_name.strip()
    with _LOCK:
        data = _load()
        apps = data["apps"]
        hit = next((k for k in list(apps) if k == key or k.casefold() == key.casefold()), None)
        if hit is None:
            return False
        del apps[hit]
        _save(data)
        return True


def revoke_all() -> int:
    with _LOCK:
        data = _load()
        n = len(data["apps"])
        data["apps"] = {}
        _save(data)
        return n


def list_installed_with_access() -> dict[str, Any]:
    """Start-menu apps plus whether each is granted. Used by the Permissions tab."""
    from void.control import app_groups
    from void.control import apps as apps_mod

    installed = apps_mod.installed()
    names = sorted(installed.keys(), key=str.casefold)
    with _LOCK:
        grants = _load()["apps"]
        pol = dict(_load()["policy"])
    granted_keys = {k for k, v in grants.items() if isinstance(v, dict)}
    rows = []
    for name in names:
        meta = grants.get(name) or next(
            (v for k, v in grants.items() if k.casefold() == name.casefold() and isinstance(v, dict)),
            None,
        )
        rows.append(
            {
                "name": name,
                "granted": bool(isinstance(meta, dict) and meta.get("forever", True)),
                "granted_at": float(meta.get("granted_at") or 0) if isinstance(meta, dict) else 0,
                "group": app_groups.group_of(name, installed[name]),
            }
        )
    # Orphan grants (renamed / uninstalled apps) still show so they can be revoked.
    for key, meta in sorted(grants.items(), key=lambda x: x[0].casefold()):
        if not isinstance(meta, dict):
            continue
        if any(str(r["name"]).casefold() == key.casefold() for r in rows):
            continue
        rows.append(
            {
                "name": key,
                "granted": bool(meta.get("forever", True)),
                "granted_at": float(meta.get("granted_at") or 0),
                "missing": True,
                "group": app_groups.group_of(key),
            }
        )
    return {
        "policy": pol,
        "apps": rows,
        "groups": app_groups.groups(),
        "granted_count": sum(1 for r in rows if r.get("granted")),
        "installed_count": len(names),
        "granted_names": sorted(granted_keys, key=str.casefold),
    }


def may_open(app_name: str) -> tuple[bool, str]:
    """Whether VOID may launch this app. Default deny unless granted when require_grant is on."""
    pol = policy()
    if not pol.get("require_grant", True):
        return True, "policy allows without grant"
    if is_granted(app_name):
        return True, "granted on Permissions"
    return (
        False,
        f"NEEDS_PERMISSION: open_app:{app_name}. Grant it on the Permissions tab (or Always allow in chat), "
        f"then ask again. VOID will not open apps you have not allowed.",
    )


def should_focus(owner_text: str) -> bool:
    """Focus only when the owner explicitly asked — never steal the foreground by default."""
    pol = policy()
    if not pol.get("focus_only_when_asked", True):
        return True
    return bool(
        __import__("re").search(
            r"\b(focus|bring(\s+\w+){0,3}\s+(to\s+)?(front|foreground)|switch\s+to|show\s+me|pull\s+up|bring\s+up)\b",
            owner_text or "",
            __import__("re").IGNORECASE,
        )
    )


def block_interrupt() -> bool:
    """True when a fullscreen game/presentation means VOID must not steal focus or pop apps."""
    pol = policy()
    if not pol.get("never_interrupt_fullscreen", True):
        return False
    try:
        from void.control import activity

        # shell_state: 3 = full-screen game, 4 = presentation
        return int(activity.shell_state()) in (activity.FULL_SCREEN_GAME, activity.PRESENTING)
    except Exception:
        return False
