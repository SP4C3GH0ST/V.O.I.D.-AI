"""Which window belongs to an app, and what is on top of it.

A title alone misleads: a web page or a spreadsheet about an app carries its name too, and an app that is still
starting shows only a splash. So the program behind the window counts first, and its dialogs and menus count as part
of it.
"""

from __future__ import annotations

import ctypes
import re
import time
from ctypes import wintypes
from dataclasses import dataclass

from void.control.windows import _process_image_name

BROWSERS = {"chrome", "msedge", "firefox", "brave", "opera"}
_CALLED = {"msedge": "edge"}
# The browser's own name at the end of a title: a tab, not an app that merely runs in the browser's program.
_TAB = re.compile(
    r"\b(?:google chrome|microsoft\W*\s*edge|mozilla firefox|brave|opera)\b\W*\w*\W*$", re.IGNORECASE
)
# Programs that show the windows of many apps. Their name says nothing about which one it is.
_HOSTS = {"applicationframehost.exe", "explorer.exe", "javaw.exe", "java.exe", "python.exe", "pythonw.exe"}
# The taskbar and the desktop belong to explorer.exe, like File Explorer's windows do.
_SHELL = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Progman", "WorkerW"}
_MENU = "#32768"
_STARTING_S = 45.0


@dataclass(frozen=True)
class Window:
    hwnd: int
    title: str
    process: str
    pid: int
    box: tuple[int, int, int, int]
    """Left, top, right, bottom on the desktop."""
    minimised: bool = False
    inner: int = 0
    """For a store app: the process of the app itself. Its window belongs to a frame that Windows provides."""

    def is_of(self, pid: int, process: str) -> bool:
        """Whether something this process does, such as recording, is done by this app."""
        if pid in (self.pid, self.inner):
            return True
        return process.casefold() == self.process.casefold() and process.casefold() not in _HOSTS

    @property
    def area(self) -> int:
        return max(0, self.box[2] - self.box[0]) * max(0, self.box[3] - self.box[1])


def _compact(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.casefold())


def rank(name: str, title: str, process: str, exe: str = "") -> int:
    """How surely a window belongs to the app. 0 when it only mentions it, like a web page or a file about it."""
    hint, shown = _compact(name), _compact(title)
    proc = _compact(process.casefold().removesuffix(".exe"))
    if (
        exe
        and process.casefold() == exe.casefold()
        and process.casefold() not in _HOSTS
        and proc not in BROWSERS
    ):
        return 5
    if proc in BROWSERS:
        tab = bool(_TAB.search(title))
        if _CALLED.get(proc, proc) in hint:
            return 3 if tab else 1
        # A web app has a window of its own and starts its title with its name.
        return 3 if hint and shown.startswith(hint) and not tab else 0
    if shown == hint:
        return 4
    if len(hint) >= 4 and len(proc) >= 4 and (hint in proc or proc in hint):
        return 3
    if process.casefold() in ("applicationframehost.exe", "explorer.exe") and hint in shown:
        return 2
    return 1 if re.search(rf"(?:-|\u2014|\|)\s*{re.escape(name)}\s*$", title, re.IGNORECASE) else 0


def program_of(app: str) -> str:
    """The app's own program, "Audacity.exe", when the Start menu names it. Empty for store and web apps."""
    from void.control import apps

    at = apps.known(86_400.0).get(app, "")
    return at.replace("/", "\\").rsplit("\\", 1)[-1] if at.casefold().endswith(".exe") else ""


def _text(hwnd: int, *, kind: bool = False) -> str:
    buffer = ctypes.create_unicode_buffer(256)
    user32 = ctypes.windll.user32
    (user32.GetClassNameW if kind else user32.GetWindowTextW)(hwnd, buffer, 256)
    return buffer.value


def _pid(hwnd: int) -> int:
    pid = wintypes.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def _box(hwnd: int) -> tuple[int, int, int, int]:
    rect = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom


def _inner(hwnd: int) -> int:
    child = ctypes.windll.user32.FindWindowExW(hwnd, None, "Windows.UI.Core.CoreWindow", None)
    return _pid(child) if child else 0


def _visible() -> list[int]:
    """Every visible top-level window, the front one first."""
    user32 = ctypes.windll.user32
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)  # type: ignore[untyped-decorator]
    def visit(hwnd: int, _lparam: int) -> bool:
        if user32.IsWindowVisible(hwnd):
            found.append(int(hwnd))
        return True

    user32.EnumWindows(visit, 0)
    return found


def read(hwnd: int) -> Window:
    pid = _pid(hwnd)
    program = _process_image_name(pid)
    away = bool(ctypes.windll.user32.IsIconic(hwnd))
    inner = _inner(hwnd) if program.casefold() == "applicationframehost.exe" else 0
    return Window(hwnd, _text(hwnd), program, pid, _box(hwnd), away, inner)


def windows_of(app: str) -> list[Window]:
    """The app's windows, the one to work in first. Splash screens and tool strips come last."""
    exe = program_of(app)
    user32 = ctypes.windll.user32
    found: list[tuple[int, int, int, int, Window]] = []
    for at, hwnd in enumerate(_visible()):
        title = _text(hwnd)
        if not title or "v.o.i.d" in title.casefold() or _text(hwnd, kind=True) in _SHELL:
            continue
        window = read(hwnd)
        sure = rank(app, title, window.process, exe)
        if not sure:
            continue
        owned = int(user32.GetWindow(hwnd, 4) or 0) != 0  # GW_OWNER: a dialog of another window
        full = window.minimised or window.area >= 400 * 300
        found.append((-sure, int(owned), int(not full), at, window))
    found.sort(key=lambda row: row[:4])
    return [row[4] for row in found]


def on_top_of(window: Window) -> list[Window]:
    """Dialogs and open menus of this window, the lowest first. They are windows of their own to Windows."""
    user32 = ctypes.windll.user32
    out: list[Window] = []
    for hwnd in _visible():
        if hwnd == window.hwnd or _pid(hwnd) != window.pid or user32.IsIconic(hwnd):
            continue
        owner = int(user32.GetWindow(hwnd, 4) or 0)
        for _ in range(4):
            if not owner or owner == window.hwnd:
                break
            owner = int(user32.GetWindow(owner, 4) or 0)
        if owner == window.hwnd or _text(hwnd, kind=True) == _MENU:
            found = read(hwnd)
            if found.area >= 40 * 20:
                out.append(found)
    return out[::-1]


def takes_input(hwnd: int) -> bool:
    """False while a question of the app has to be answered first."""
    return bool(ctypes.windll.user32.IsWindowEnabled(hwnd))


def shown(hwnd: int) -> bool:
    return bool(ctypes.windll.user32.IsWindowVisible(hwnd))


def is_busy(window: Window) -> bool:
    """True while the window does not answer, as during a long start."""
    return bool(ctypes.windll.user32.IsHungAppWindow(window.hwnd))


def just_started(app: str) -> bool:
    """The app's program runs since a moment ago. It is still coming up, so it must not be started again."""
    exe = program_of(app).casefold()
    if not exe or exe in _HOSTS:
        return False
    import psutil

    since = time.time() - _STARTING_S
    return any(
        str(p.info.get("name") or "").casefold() == exe and float(p.info.get("create_time") or 0) > since
        for p in psutil.process_iter(["name", "create_time"])
    )


def settled(app: str, timeout_s: float = 20.0, quiet_s: float = 0.9) -> Window | None:
    """The app's main window once it stays the same and answers. None when none came in time."""
    deadline = time.monotonic() + timeout_s
    seen: tuple[int, str] | None = None
    since = 0.0
    last: Window | None = None
    while time.monotonic() < deadline:
        found = windows_of(app)
        full = [w for w in found if w.minimised or w.area >= 400 * 300]
        last = full[0] if full else found[0] if found else None
        if last is not None and full and not is_busy(last):
            now = (last.hwnd, last.title)
            if now != seen:
                seen, since = now, time.monotonic()
            elif time.monotonic() - since >= quiet_s:
                return last
        time.sleep(0.15)
    return last


# Where the owner had V.O.I.D. work last. There is one screen, so there is one such place, whichever chat it was.
_PLACE: tuple[str, float] | None = None
_PLACE_S = 1800.0


def work_in(app: str) -> None:
    global _PLACE
    _PLACE = (app, time.monotonic())


def worked_in() -> str | None:
    """The app V.O.I.D. last worked in, while that is recent and the app is still open."""
    if _PLACE is None or time.monotonic() - _PLACE[1] > _PLACE_S:
        return None
    try:
        return _PLACE[0] if windows_of(_PLACE[0]) else None
    except (AttributeError, OSError):
        return None


def leave() -> None:
    global _PLACE
    _PLACE = None
