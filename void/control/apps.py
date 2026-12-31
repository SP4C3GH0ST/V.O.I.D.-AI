"""Open an installed app or a website, as if the owner had clicked it in the Start menu.

Apps start through Windows' own shell (no arguments, no VOID rights). Websites open in the
default browser, or Chrome when the owner named Chrome.
"""

from __future__ import annotations

import contextlib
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
    r"search\s+for|play\s+(a\s+)?(video|song|music)|show\s+me\s+a\s+video|"
    r"any\s+video|don'?t\s+see|do\s+not\s+see|no\s+video|not\s+playing|where\s+is\s+the\s+video)\b",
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
        # Where PowerShell keeps its module index, when a PC sets it. Without it the index is built again each time.
        "PSMODULEANALYSISCACHEPATH",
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


_KNOWN: tuple[float, dict[str, str]] | None = None


def known(max_age_s: float = 600.0) -> dict[str, str]:
    """`installed()`, asked again only when the last answer is old. Empty where there is no Start menu to read."""
    global _KNOWN
    if _KNOWN is None or time.monotonic() - _KNOWN[0] > max_age_s:
        try:
            _KNOWN = (time.monotonic(), installed())
        except (OSError, AttributeError, ValueError, subprocess.SubprocessError):
            return {}
    return _KNOWN[1]


def words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


def _compact(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def match(wanted: str, names: list[str]) -> str:
    """The one app that is meant. Refuses rather than guesses between several."""
    asked = words(wanted)
    exact = [n for n in names if words(n) == asked]
    core = (asked - _FILLER) or asked
    found = (
        exact or [n for n in names if words(n) - _FILLER == core] or [n for n in names if core <= words(n)]
    )
    if not found:
        # "VisualStudioCode" is the installed "Visual Studio Code"; speech also drops or swaps a letter.
        from void.personal.profile import meant_app

        compact = _compact(wanted)
        spoken = [compact, *(compact.removesuffix(end) for end in ("app", "application"))]
        meant = next((app for name in spoken if (app := meant_app(name))), None)
        if meant:
            compact = _compact(meant)
        elif compact.endswith("app") and len(compact) > 6:
            compact = compact[:-3]
        if len(compact) >= 4:
            found = [n for n in names if _compact(n) == compact]
        if not found and len(compact) >= 6:
            from difflib import SequenceMatcher

            scored = sorted(
                ((SequenceMatcher(None, compact, _compact(n)).ratio(), n) for n in names),
                reverse=True,
            )
            close = [n for score, n in scored if score >= 0.84]
            if len({n.lower() for n in close}) == 1:
                found = close[:1]
    if not found:
        raise CannotOpen(f"no installed app is called {wanted[:60]!r}")
    if len({n.lower() for n in found}) > 1:
        raise CannotOpen(f"several apps match: {', '.join(sorted(found)[:6])}. Ask which one is meant")
    return found[0]


def _shell_open(target: str) -> None:
    """Open a shell:AppsFolder id, file, or URL with a normal user environment.

    A stripped env + explorer.exe from the background API process often launches nothing
    visible. ShellExecute / startfile with the full inherited env is what actually works.
    """
    import ctypes

    try:
        rc = int(ctypes.windll.shell32.ShellExecuteW(None, "open", target, None, None, 1))
        if rc > 32:
            return
    except Exception:  # noqa: S110
        pass
    try:
        os.startfile(target)  # noqa: S606 - opens like a double-click
        return
    except (AttributeError, OSError):
        pass
    subprocess.Popen(  # noqa: S603
        [_system("explorer.exe"), target],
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


def _want_chrome(owner_text: str) -> bool:
    spoken = words(owner_text)
    return "chrome" in spoken or bool(_BROWSER_TASK.search(owner_text))


def _open_url(url: str, owner_text: str) -> str:
    """Launch a URL. Returns 'chrome' or 'default'. Chrome for named Chrome or browser/video tasks."""
    if _want_chrome(owner_text):
        chrome = _chrome_exe()
        if chrome is None and "chrome" in words(owner_text):
            raise CannotOpen("Google Chrome is not installed")
        if chrome:
            # Full user env — Chrome needs USERNAME / LOCALAPPDATA / etc.
            subprocess.Popen(  # noqa: S603
                [chrome, url],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return "chrome"
    try:
        os.startfile(url)  # noqa: S606 - opens like a double-click
    except (AttributeError, OSError):
        _shell_open(url)
    return "default"


def _reuse_tab(url: str) -> bool:
    from void.control import browser

    return browser.reuse_tab(url)


_BROWSER_PROCS = frozenset({"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe"})


def _browser_window_seen(timeout_s: float = 8.0) -> bool:
    """True when a browser (or YouTube-titled) window is visible."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        for w in list_visible_windows():
            proc = str(w.get("process") or "").lower()
            title = str(w.get("title") or "").casefold()
            if proc in _BROWSER_PROCS or "youtube" in title:
                return True
        time.sleep(0.3)
    return False


def first_youtube_watch(urls: list[str] | set[str] | tuple[str, ...]) -> str | None:
    """First YouTube watch / youtu.be / shorts URL, or None."""
    for raw in urls:
        parts = urlsplit(raw.strip())
        host = (parts.hostname or "").lower()
        if host in ("youtu.be", "www.youtu.be") and (parts.path or "/").strip("/"):
            vid = (parts.path or "/").strip("/").split("/")[0]
            if vid:
                return f"https://www.youtube.com/watch?v={vid}"
        if host.endswith("youtube.com"):
            path = parts.path or "/"
            if path.startswith("/watch"):
                return (
                    parts.geturl()
                    if parts.scheme == "https"
                    else f"https://www.youtube.com{path}?{parts.query}"
                )
            if path.startswith("/shorts/"):
                vid = path.split("/")[2] if len(path.split("/")) > 2 else ""
                if vid:
                    return f"https://www.youtube.com/watch?v={vid}"
            q = parts.query or ""
            m = re.search(r"(?:^|&)v=([A-Za-z0-9_-]{6,})", q)
            if m:
                return f"https://www.youtube.com/watch?v={m.group(1)}"
    return None


def play_query(owner_text: str) -> str:
    """Search text for a YouTube play ask, with filler stripped."""
    q = re.sub(
        r"\b(open|play|watch|show|launch|please|for me|on youtube|in chrome|the browser|"
        r"a video|any video|the video|videos?|youtube|chrome|google|"
        r"that you want|i want you to|can you|could you|create a video of)\b",
        " ",
        owner_text,
        flags=re.IGNORECASE,
    )
    q = " ".join(q.split())
    return q or "nature documentary"


def _windows() -> set[tuple[str, str]]:
    return {(str(w["title"]), str(w["process"])) for w in list_visible_windows()}


def _already_open(name: str) -> bool:
    """True when a window of this app is already visible, so VOID must not launch it again."""
    core = words(name) - _FILLER or words(name)
    proc_bits = {w for w in core if len(w) >= 3}
    for title, proc in _windows():
        if core <= words(title):
            return True
        proc_l = proc.casefold().removesuffix(".exe")
        if proc_bits and any(bit in proc_l or bit in title.casefold() for bit in proc_bits):
            return True
    return False


def _seen(before: set[tuple[str, str]], name: str, timeout_s: float) -> bool:
    """A window that is new, or one that already belonged to the app."""
    core = words(name) - _FILLER or words(name)
    # Steam → steam / steamwebhelper; Chrome → chrome.
    proc_bits = {w for w in core if len(w) >= 3}
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        now = _windows()
        if now - before:
            return True
        for title, proc in now:
            if core <= words(title):
                return True
            proc_l = proc.casefold().removesuffix(".exe")
            if proc_bits and any(bit in proc_l or bit in title.casefold() for bit in proc_bits):
                return True
        time.sleep(0.3)
    return False


def open_app(
    wanted: str,
    owner_text: str,
    timeout_s: float = 12.0,
    *,
    focus: bool = False,
    again: bool = False,
) -> tuple[str, bool]:
    """Start the app. Returns its name, and whether a window of it was seen.

    `again` starts it even when a window of it is open, for an owner who asked for a new one.

    Does not steal focus unless `focus` is True — so VOID does not interrupt the owner's work.
    """
    from void.control.windows import focus_process, focus_window

    apps = installed()
    name = match(wanted, list(apps))
    core = words(name) - _FILLER or words(name)
    named = bool(core & words(owner_text)) or _compact(name) in _compact(owner_text)
    if not named:
        spoken = _compact(owner_text)
        # Lighting asks mean this PC's lighting app even when they only said "warm lighting".
        light_name = ""
        aliases: list[str] = []
        try:
            from void.personal.profile import lighting_app, load_profile

            light_name = lighting_app()
            aliases = [str(x) for x in (load_profile().get("lighting") or {}).get("aliases") or []]
        except Exception:
            light_name = ""
        named = (
            bool(light_name)
            and name.casefold() == light_name.casefold()
            and (
                _compact(light_name) in spoken
                or any(_compact(alias) in spoken for alias in aliases if alias)
                or bool(
                    re.search(
                        r"\b(lighting|warm\s+light|cool\s+light|dynamic(\s+\w+){0,2}\s+themes?|music\s+sync|"
                        r"(summer|winter|autumn|spring)\s+theme)\b",
                        owner_text,
                        re.IGNORECASE,
                    )
                )
            )
        )
    browser = bool(core & _BROWSER_APPS) or "chrome" in name.casefold()
    if not named and not (browser and _BROWSER_TASK.search(owner_text)):
        raise CannotOpen(f"{name} was not named in the message, so it was not opened")
    if not again and _already_open(name):
        from void.control import cursor

        cursor.point_at_window(name.split()[0])
        if focus:
            try:
                focus_window(name.split()[0])
            except Exception:
                with contextlib.suppress(Exception):
                    focus_window(name)
        return name, True
    before = _windows()
    _shell_open(f"shell:AppsFolder\\{apps[name]}")
    seen = _seen(before, name, timeout_s)
    if seen:
        from void.control import cursor

        cursor.point_at_window(name.split()[0])
    if seen and focus:
        # Only when the owner asked to bring it forward.
        proc_guesses = {
            "steam": ("steam.exe", "steamwebhelper.exe"),
            "google chrome": ("chrome.exe",),
            "chrome": ("chrome.exe",),
            "spotify": ("spotify.exe",),
            "discord": ("discord.exe",),
            "notepad": ("notepad.exe",),
        }.get(name.casefold(), ())
        focused = False
        for proc in proc_guesses:
            try:
                focus_process(proc)
                focused = True
                break
            except Exception:  # noqa: S112
                continue
        if not focused:
            try:
                focus_window(name.split()[0])
            except Exception:
                with contextlib.suppress(Exception):
                    focus_window(name)
    return name, seen


def _host_named(host: str, owner_text: str) -> bool:
    labels = [p for p in host.split(".")[:-1] if p not in ("www", "co", "com", "music")]
    # music.youtube.com → also accept "youtube" + "music" from the owner.
    if host.endswith("youtube.com") or host == "youtu.be":
        spoken = "".join(_WORD.findall(owner_text.lower()))
        return (
            "youtube" in spoken
            or "youtu" in spoken
            or bool(_BROWSER_TASK.search(owner_text))
            or bool(re.search(r"\b(video|videos)\b", owner_text, re.IGNORECASE))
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


def open_website(url: str, owner_text: str, known: set[str]) -> tuple[str, bool, str]:
    """Show a page in the owner's browser.

    Full search / watch / music URLs stay intact when the owner asked to search or play, or when the
    URL came from this turn's tools. Otherwise only the site front page opens (so page text cannot
    smuggle a path). The host must be named by the owner or already known this turn.

    Returns (url, window_seen, detail). window_seen is True only when a browser window appeared.
    """
    from void.control.windows import focus_process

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
    wants_new = bool(re.search(r"\b(new tab|new window|another tab|separate tab)\b", owner_text, re.I))
    if not wants_new and _reuse_tab(target):
        return target, True, f"{target} in the tab already open for {host}; window focused"
    browser = _open_url(target, owner_text)
    seen = _browser_window_seen(8.0)
    focused = False
    if seen:
        try:
            if browser == "chrome":
                focus_process("chrome.exe")
            else:
                for proc in ("chrome.exe", "msedge.exe", "firefox.exe", "brave.exe"):
                    try:
                        focus_process(proc)
                        break
                    except Exception:  # noqa: S112
                        continue
            focused = True
        except Exception:
            focused = False
    detail = f"{target} via {browser}"
    if not seen:
        detail += "; no browser window was seen"
    elif not focused:
        detail += "; window seen but could not focus"
    else:
        detail += "; window focused"
    return target, seen, detail


def youtube_search_url(query: str) -> str:
    return f"https://www.youtube.com/results?search_query={quote_plus(query.strip())}"


def youtube_music_search_url(query: str) -> str:
    return f"https://music.youtube.com/search?q={quote_plus(query.strip())}"


def google_search_url(query: str) -> str:
    return f"https://www.google.com/search?q={quote_plus(query.strip())}"
