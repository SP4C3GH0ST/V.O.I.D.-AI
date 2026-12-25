"""Open an installed app or a website, as if the owner had clicked it in the Start menu.

Apps start through Windows' own shell (no arguments, no VOID rights). Websites open in the
default browser, or Chrome when the owner named Chrome.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import quote_plus, urlsplit

from void.control.windows import list_visible_windows

_LIST = (
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
    "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"
)
# Links and uninstallers in the Start menu are not apps to open.
_SKIP_NAME = re.compile(r"uninstall|remove ", re.IGNORECASE)
_WORD = re.compile(r"[a-z0-9]+")
_FILLER = {"the", "app", "application", "program", "my", "for", "windows", "microsoft", "google"}
_BROWSER_APPS = {"chrome", "edge", "firefox", "brave", "opera", "browser"}
# Owner asked for a site/video — Chrome may open even if they did not say "Chrome".
_BROWSER_TASK = re.compile(
    r"\b(youtube|youtu\.?be|google|browser|website|web\s*page|https?://|www\.|"
    r"search\s+for|play\s+(a\s+)?(video|song|music)|show\s+me\s+a\s+video)\b",
    re.IGNORECASE,
)
# Owner asked to search / play / watch — keep path+query instead of stripping to the homepage.
_WANTS_DEEP = re.compile(
    r"\b(search|searches|find|look\s*up|play|watch|listen|stream|query|video|videos|song|songs|"
    r"music|track|playlist|results?|google|show\s+me)\b",
    re.IGNORECASE,
)
_SAFE_PATH = re.compile(
    r"^/(results|watch|search|playlist|channel|feed|@|shorts|music)(/|$)",
    re.IGNORECASE,
)
_SAFE_QUERY = re.compile(r"(^|&)(q|search_query|v|list)=", re.IGNORECASE)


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
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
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


def _chrome_exe() -> str | None:
    local = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        Path(local) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
        / "Google"
        / "Chrome"
        / "Application"
        / "chrome.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
        / "Google"
        / "Chrome"
        / "Application"
        / "chrome.exe",
    ]
    for path in candidates:
        if path.is_file():
            return str(path)
    return None


def _open_url(url: str, owner_text: str) -> None:
    """Default browser, or Chrome when the owner named Chrome."""
    spoken = words(owner_text)
    if "chrome" in spoken:
        chrome = _chrome_exe()
        if chrome:
            subprocess.Popen(  # noqa: S603
                [chrome, url],
                env=_env(),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return
    _shell_open(url)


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
    core = words(name) - _FILLER or words(name)
    named = bool(core & words(owner_text))
    browser = bool(core & _BROWSER_APPS) or "chrome" in name.casefold()
    if not named and not (browser and _BROWSER_TASK.search(owner_text)):
        raise CannotOpen(f"{name} was not named in the message, so it was not opened")
    before = _windows()
    _shell_open(f"shell:AppsFolder\\{apps[name]}")
    return name, _seen(before, name, timeout_s)


def _host_named(host: str, owner_text: str) -> bool:
    labels = [p for p in host.split(".")[:-1] if p not in ("www", "co", "com", "music")]
    # music.youtube.com → also accept "youtube" + "music" from the owner.
    if host.endswith("youtube.com") or host == "youtu.be":
        return "youtube" in "".join(_WORD.findall(owner_text.lower())) or "youtu" in "".join(
            _WORD.findall(owner_text.lower())
        )
    if host.endswith("google.com"):
        return "google" in "".join(_WORD.findall(owner_text.lower()))
    spoken = "".join(_WORD.findall(owner_text.lower()))
    return bool(labels) and all(re.sub("-", "", p) in spoken for p in labels)


def _keep_deep_link(url: str, owner_text: str, known: set[str]) -> bool:
    """True when path/query may stay — owner asked to search/play, or this turn already found the URL."""
    if url in known:
        return True
    if _WANTS_DEEP.search(owner_text):
        return True
    parts = urlsplit(url)
    if _SAFE_PATH.match(parts.path or "/"):
        return True
    if parts.query and _SAFE_QUERY.search(parts.query):
        return True
    return False


def open_website(url: str, owner_text: str, known: set[str]) -> str:
    """Show a page in the owner's browser.

    Full search / watch / music URLs stay intact when the owner asked to search or play, or when the
    URL came from this turn's tools. Otherwise only the site front page opens (so page text cannot
    smuggle a path). The host must be named by the owner or already known this turn.
    """
    raw = url.strip()
    parts = urlsplit(raw if "://" in raw else f"https://{raw}")
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", host) or parts.username:
        raise CannotOpen("only https addresses can be opened")
    if raw in known or parts.geturl() in known:
        target = parts.geturl()
    elif not _host_named(host, owner_text):
        raise CannotOpen(f"{host} was not named in the message, so it was not opened")
    elif _keep_deep_link(parts.geturl(), owner_text, known):
        target = parts.geturl()
    else:
        target = f"https://{host}/"
    _open_url(target, owner_text)
    return target


def youtube_search_url(query: str) -> str:
    return f"https://www.youtube.com/results?search_query={quote_plus(query.strip())}"


def youtube_music_search_url(query: str) -> str:
    return f"https://music.youtube.com/search?q={quote_plus(query.strip())}"


def google_search_url(query: str) -> str:
    return f"https://www.google.com/search?q={quote_plus(query.strip())}"
