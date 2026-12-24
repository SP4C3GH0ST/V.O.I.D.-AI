"""Open an installed app or a website, as if the owner had clicked it in the Start menu.

Only entries of the Start menu can be started, always without arguments, and through Windows' own shell, so they
get neither V.O.I.D.'s environment nor its rights. There is no way to pass a command.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import urlsplit

from void.control.windows import list_visible_windows

_LIST = (
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
    "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"
)
# Links and uninstallers in the Start menu are not apps to open.
_SKIP_NAME = re.compile(r"uninstall|remove ", re.IGNORECASE)
_WORD = re.compile(r"[a-z0-9]+")
_FILLER = {"the", "app", "application", "program", "my", "for", "windows", "microsoft", "google"}


class CannotOpen(ValueError):
    """Safe to show to the owner."""


def _system(*parts: str) -> str:
    return str(Path(os.environ.get("SYSTEMROOT", r"C:\Windows")).joinpath(*parts))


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
    )
    return {k: os.environ[k] for k in keep if k in os.environ}


def installed() -> dict[str, str]:
    """Start menu names and their ids."""
    done = subprocess.run(  # noqa: S603
        [_system("System32", "WindowsPowerShell", "v1.0", "powershell.exe"), "-NoProfile", "-Command", _LIST],
        env=_env(),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=20,
        creationflags=subprocess.CREATE_NO_WINDOW,
        check=True,
    )
    rows = json.loads(done.stdout.decode("utf-8", "replace") or "[]")
    rows = rows if isinstance(rows, list) else [rows]
    return {
        str(r["Name"]): str(r["AppID"])
        for r in rows
        if not _SKIP_NAME.search(str(r["Name"])) and "://" not in str(r["AppID"])
    }


def words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


def match(wanted: str, names: list[str]) -> str:
    """The one app that is meant. Refuses rather than guesses between several."""
    asked = words(wanted)
    exact = [n for n in names if words(n) == asked]
    core = (asked - _FILLER) or asked
    found = (
        exact or [n for n in names if words(n) - _FILLER == core] or [n for n in names if core <= words(n)]
    )
    if not found:
        raise CannotOpen(f"no installed app is called {wanted[:60]!r}")
    if len({n.lower() for n in found}) > 1:
        raise CannotOpen(f"several apps match: {', '.join(sorted(found)[:6])}. Ask which one is meant")
    return found[0]


def _shell_open(target: str) -> None:
    subprocess.Popen(  # noqa: S603
        [_system("explorer.exe"), target],
        env=_env(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _windows() -> set[tuple[str, str]]:
    return {(str(w["title"]), str(w["process"])) for w in list_visible_windows()}


def _seen(before: set[tuple[str, str]], name: str, timeout_s: float) -> bool:
    """A window that is new, or one that already belonged to the app."""
    core = words(name) - _FILLER or words(name)
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        now = _windows()
        if now - before or any(core <= words(title) for title, _ in now):
            return True
        time.sleep(0.3)
    return False


def open_app(wanted: str, owner_text: str, timeout_s: float = 12.0) -> tuple[str, bool]:
    """Start the app. Returns its name, and whether a window of it was seen."""
    apps = installed()
    name = match(wanted, list(apps))
    if not (words(name) - _FILLER or words(name)) & words(owner_text):
        raise CannotOpen(f"{name} was not named in the message, so it was not opened")
    before = _windows()
    _shell_open(f"shell:AppsFolder\\{apps[name]}")
    return name, _seen(before, name, timeout_s)


def open_website(url: str, owner_text: str, known: set[str]) -> str:
    """Show a page in the owner's browser: one that this turn found, or the front page of a site he named.

    Otherwise text on a web page could make the model send something out inside an address.
    """
    parts = urlsplit(url if "://" in url else f"https://{url}")
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", host) or parts.username:
        raise CannotOpen("only https addresses can be opened")
    if url in known:
        target = url
    else:
        labels = [p for p in host.split(".")[:-1] if p not in ("www", "co", "com")]
        spoken = "".join(_WORD.findall(owner_text.lower()))
        if not labels or not all(re.sub("-", "", p) in spoken for p in labels):
            raise CannotOpen(f"{host} was not named in the message, so it was not opened")
        target = f"https://{host}/"
    _shell_open(target)
    return target
