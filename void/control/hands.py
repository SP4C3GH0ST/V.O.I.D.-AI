"""General screen control: look at the screen, move VOID's own pointer, click, type.

No per-app script. The model sees a screenshot and chooses the next click. Frames from the session are
kept only until the turn ends, then deleted permanently (not sent to the Recycle Bin).
"""

from __future__ import annotations

import base64
import contextlib
import ctypes
import io
import re
import shutil
import tempfile
import threading
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any

from PIL import ImageGrab

from void.control import controls, sound, target
from void.control.controls import Spot

_LOCK = threading.Lock()
_SESSION: Path | None = None
_LAST: tuple[int, int, int, int, float] | None = None
"""Virtual-screen origin x, y, shot width, shot height, scale from shot pixels to screen pixels."""
_LAST_HWND: int | None = None
_SPOTS: list[Spot] = []
"""The numbered controls of the last look."""
_SHOWN: Any = None
"""The last look as a small grey picture, to tell what an action changed."""
_IDLE: dict[tuple[int, str], int] = {}
"""How often in a row a control was pressed without any change in its window."""
_LAST_PRESS: tuple[int, str] | None = None
_VOID_HIDDEN: list[int] = []
_ORB_HIDDEN: list[int] = []
_PREV_FG: int | None = None

MAX_WIDTH = 1280
_DESKTOP = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}
_NOT_PRESSED = "\u201c{}\u201d is a payment, delete or sign-out control, so it was not pressed"
RISKY = re.compile(
    r"\b(pay|payment|buy|purchase|checkout|check\s*out|place\s+order|subscribe|delete|remove|sign\s*out|log\s*out|"
    r"uninstall|format|factory\s+reset)\b",
    re.IGNORECASE,
)


class HandsError(RuntimeError):
    """Safe to show the owner."""


def _session() -> Path:
    global _SESSION
    if _SESSION is None:
        _SESSION = Path(tempfile.mkdtemp(prefix="void-hands-"))
    return _SESSION


def _void_windows() -> list[int]:
    """Main VOID window (not the ambient orb)."""
    user32 = ctypes.windll.user32
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)  # type: ignore[untyped-decorator]
    def visit(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd) and hwnd not in _VOID_HIDDEN:
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.lower()
        if title == "v.o.i.d." or title.startswith("v.o.i.d"):
            if "ambient orb" not in title:
                found.append(int(hwnd))
        return True

    user32.EnumWindows(visit, 0)
    return found


def yield_screen() -> None:
    """Minimize VOID so other apps can be seen and clicked."""
    global _VOID_HIDDEN
    user32 = ctypes.windll.user32
    for hwnd in _void_windows():
        if hwnd not in _VOID_HIDDEN:
            user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE
            _VOID_HIDDEN.append(hwnd)
    global _ORB_HIDDEN
    for hwnd in _orb_windows():
        user32.ShowWindow(hwnd, 0)
        if hwnd not in _ORB_HIDDEN:
            _ORB_HIDDEN.append(hwnd)


def restore_screen() -> None:
    """Bring VOID back after screen work."""
    global _VOID_HIDDEN, _PREV_FG, _ORB_HIDDEN
    user32 = ctypes.windll.user32
    for hwnd in _VOID_HIDDEN:
        if user32.IsWindow(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    _VOID_HIDDEN = []
    for hwnd in _ORB_HIDDEN:
        if user32.IsWindow(hwnd):
            user32.ShowWindow(hwnd, 4)
    _ORB_HIDDEN = []
    if _PREV_FG and user32.IsWindow(_PREV_FG):
        with contextlib.suppress(Exception):
            user32.SetForegroundWindow(_PREV_FG)
    _PREV_FG = None


def end_session() -> None:
    """Delete every frame from this turn. Permanent delete, not the Recycle Bin."""
    global _SESSION, _LAST, _LAST_HWND, _SHOWN, _LAST_PRESS
    folder, _SESSION, _LAST, _LAST_HWND = _SESSION, None, None, None
    _SHOWN = _LAST_PRESS = None
    _IDLE.clear()
    _SPOTS.clear()
    if folder is not None:
        shutil.rmtree(folder, ignore_errors=True)
    restore_screen()
    from void.control import cursor

    cursor.hide()


def _named(name: str) -> target.Window | None:
    """The window of the app with this name, else the largest one with these words in its title."""
    found = target.windows_of(name)
    if found and found[0].minimised:
        ctypes.windll.user32.ShowWindow(found[0].hwnd, 9)
        time.sleep(0.3)
        found = target.windows_of(name)
    if found and found[0].area >= 200 * 120:
        return found[0]
    titled = _window(name)
    return target.read(titled[0]) if titled else None


def _picture(window: target.Window) -> tuple[Any, tuple[int, int, int, int]] | None:
    """The window with its dialogs and open menus, and the place of that picture on the desktop.

    To Windows a dialog is a window of its own, so a picture of the app alone would miss what blocks it.
    """
    from PIL import Image

    layers = [window, *target.on_top_of(window)]
    box = (
        min(w.box[0] for w in layers),
        min(w.box[1] for w in layers),
        max(w.box[2] for w in layers),
        max(w.box[3] for w in layers),
    )
    whole = None
    for layer in layers:
        shot = _print_window(layer.hwnd, layer.box[2] - layer.box[0], layer.box[3] - layer.box[1])
        if shot is None:
            if layer is window:
                return None
            continue
        if layer is window and _one_colour(shot):
            # Some programs draw past Windows. Those can only be seen while they are in front.
            return None
        if whole is None:
            whole = Image.new("RGB", (box[2] - box[0], box[3] - box[1]))
        whole.paste(shot, (layer.box[0] - box[0], layer.box[1] - box[1]))
    return (whole, box) if whole is not None else None


def _one_colour(shot: Any) -> bool:
    low, high = shot.convert("L").resize((64, 64)).getextrema()
    return bool(high - low <= 2)


def _small(shot: Any) -> Any:
    return shot.convert("L").resize((320, 200))


def differs(one: Any, other: Any) -> bool:
    """More than a blinking text cursor is different."""
    from PIL import ImageChops

    if one is None or other is None or one.size != other.size:
        return True
    box = ImageChops.difference(one, other).point(lambda v: 255 if v > 14 else 0).getbbox()
    return box is not None and box[2] - box[0] > 2


def picture_of(hwnd: int) -> Any:
    """The window as a small grey picture, or None when it cannot be read."""
    shot = _print_window(hwnd, *_size(target.read(hwnd)))
    return _small(shot) if shot is not None else None


def _going_on(window: target.Window) -> list[str]:
    """What a still picture does not tell: whether something in the app runs, records or plays."""
    facts = []
    began, before = time.monotonic(), picture_of(window.hwnd)
    mine = [u for u in sound.recording(0.4) if window.is_of(u.pid, u.process)]
    if mine:
        use = mine[0]
        facts.append(f"the app is recording from \u201c{use.device}\u201d at this moment")
        if use.silent:
            usual = sound.microphone()
            other = (
                f", while the microphone of this PC is \u201c{usual}\u201d"
                if usual and usual != use.device
                else ""
            )
            facts.append(f"no sound at all comes from \u201c{use.device}\u201d{other}")
    if any(window.is_of(u.pid, u.process) for u in sound.playing()):
        facts.append("sound is playing from the app")
    time.sleep(max(0.0, 0.4 - (time.monotonic() - began)))
    now = picture_of(window.hwnd)
    if before is not None and now is not None and differs(before, now):
        facts.append("something in it moves by itself (a timer, a level meter, a video or the like)")
    return facts


def _window(title_part: str) -> tuple[int, tuple[int, int, int, int]] | None:
    """HWND and screen rectangle of the best visible window whose title contains `title_part`.

    Prefers the largest real app window so tiny “already open” dialogs are not clicked instead.
    """
    user32 = ctypes.windll.user32
    best: tuple[int, int, int, int, int, int] | None = None  # area, hwnd, l, t, r, b — packed below

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)  # type: ignore[untyped-decorator]
    def visit(hwnd: int, _lparam: int) -> bool:
        nonlocal best
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        if title_part.lower() not in buf.value.lower():
            return True
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        width = rect.right - rect.left
        height = rect.bottom - rect.top
        # Ignore tiny dialogs (e.g. “already opened”).
        if width < 400 or height < 300:
            return True
        area = width * height
        if best is None or area > best[0]:
            best = (area, int(hwnd), rect.left, rect.top, rect.right, rect.bottom)
        return True

    user32.EnumWindows(visit, 0)
    if best is None:
        return None
    _area, hwnd, left, top, right, bottom = best
    return hwnd, (left, top, right, bottom)


def _print_window(hwnd: int, width: int, height: int) -> Any:
    """Capture a window even when another window is sitting on top of it."""
    from PIL import Image

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    user32.GetWindowDC.argtypes = [wintypes.HWND]
    user32.GetWindowDC.restype = wintypes.HDC
    user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
    user32.PrintWindow.restype = wintypes.BOOL
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.GetDIBits.argtypes = [
        wintypes.HDC,
        wintypes.HBITMAP,
        wintypes.UINT,
        wintypes.UINT,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.UINT,
    ]
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    hwnd_dc = user32.GetWindowDC(hwnd)
    mem_dc = gdi32.CreateCompatibleDC(hwnd_dc)
    bmp = gdi32.CreateCompatibleBitmap(hwnd_dc, width, height)
    gdi32.SelectObject(mem_dc, bmp)
    ok = user32.PrintWindow(hwnd, mem_dc, 2)

    class BitmapInfo(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    info = BitmapInfo()
    info.biSize = ctypes.sizeof(BitmapInfo)
    info.biWidth = width
    info.biHeight = -height
    info.biPlanes = 1
    info.biBitCount = 32
    buf = (ctypes.c_char * (width * height * 4))()
    gdi32.GetDIBits(mem_dc, bmp, 0, height, buf, ctypes.byref(info), 0)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mem_dc)
    user32.ReleaseDC(hwnd, hwnd_dc)
    if not ok or width < 8 or height < 8:
        return None
    try:
        return Image.frombuffer("RGB", (width, height), bytes(buf), "raw", "BGRX", 0, 1)
    except Exception:
        return None


def _front_window() -> tuple[int, tuple[int, int, int, int]] | None:
    """The window the owner has in front, once V.O.I.D. has stepped aside. None for the bare desktop."""
    user32 = ctypes.windll.user32
    own = set(_void_windows()) | set(_orb_windows())
    for _ in range(6):
        hwnd = int(user32.GetForegroundWindow() or 0)
        kind = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, kind, 64)
        if hwnd and hwnd not in own and kind.value not in _DESKTOP and not user32.IsIconic(hwnd):
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            if rect.right - rect.left >= 300 and rect.bottom - rect.top >= 200:
                return hwnd, (rect.left, rect.top, rect.right, rect.bottom)
        time.sleep(0.08)
    return None


def _monitor_box() -> tuple[int, int, int, int]:
    """The monitor the pointer is on."""
    user32 = ctypes.windll.user32

    class Info(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
        ]

    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    user32.MonitorFromPoint.restype = ctypes.c_void_p
    user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    info = Info(cbSize=ctypes.sizeof(Info))
    user32.GetMonitorInfoW(user32.MonitorFromPoint(point, 2), ctypes.byref(info))
    box = info.rcMonitor
    return box.left, box.top, box.right, box.bottom


def see(
    focus: str | None = None, *, everything: bool = False, hwnd: int | None = None
) -> tuple[str, str, int, int]:
    """Capture the named app window when it is open, otherwise the window in front, otherwise its monitor.

    A full multi-monitor desktop shrunk to 1280px makes buttons too small to click, so all of it is taken only
    when `everything` is asked for. Returns base64 JPEG, a note with the numbered controls, and the image size.
    """
    global _LAST, _LAST_HWND, _SHOWN
    user32 = ctypes.windll.user32
    yield_screen()
    window = target.read(hwnd) if hwnd else _named(focus) if focus else None
    missing = f"\u201c{focus}\u201d has no open window. " if focus and window is None else ""
    if window is None and not everything:
        front = _front_window()
        window = target.read(front[0]) if front is not None else None
    _LAST_HWND = None
    _SPOTS.clear()
    facts: list[str] = []
    if window is not None:
        _LAST_HWND = window.hwnd
        where = focus if focus and not missing else window.title or "the window in front"
        try:
            taken = _picture(window)
        except Exception:
            taken = None
        if taken is None:
            _to_front(window.hwnd)
            try:
                taken = ImageGrab.grab(bbox=window.box, all_screens=True), window.box
            except Exception as e:
                raise HandsError(f"could not capture the {where} window") from e
        shot, (origin_x, origin_y, right, bottom) = taken
        with contextlib.suppress(Exception):
            facts = _going_on(window)
        from void.control import cursor

        cursor.point_at((origin_x + right) // 2, (origin_y + bottom) // 2)
    elif everything:
        origin_x = user32.GetSystemMetrics(76)
        origin_y = user32.GetSystemMetrics(77)
        shot = ImageGrab.grab(all_screens=True)
        where = "the whole desktop, all monitors"
    else:
        origin_x, origin_y, right, bottom = _monitor_box()
        shot = ImageGrab.grab(bbox=(origin_x, origin_y, right, bottom), all_screens=True)
        where = "the desktop"
    _SHOWN = _small(shot)
    scale = 1.0
    if shot.width > MAX_WIDTH:
        scale = shot.width / MAX_WIDTH
        shot = shot.resize((MAX_WIDTH, max(1, round(shot.height / scale))))
    buf = io.BytesIO()
    shot.convert("RGB").save(buf, format="JPEG", quality=80)
    raw = buf.getvalue()
    path = _session() / f"frame-{int(time.time() * 1000)}.jpg"
    path.write_bytes(raw)
    _LAST = (origin_x, origin_y, shot.width, shot.height, scale)
    note = f"{missing}Screenshot of {where}, {shot.width}x{shot.height}."
    if facts:
        note += " Windows reports: " + "; ".join(facts) + "."
    note += (
        " Click coordinates are pixels in THIS image, origin top-left. Look at the image and click what the owner "
        "asked for."
    )
    if _LAST_HWND is not None and (spots := _controls(_LAST_HWND, path, (origin_x, origin_y), scale)):
        _SPOTS.extend(spots)
        note += (
            f"{LISTED} (screen_click_at with `control` presses one of these; use x and y for anything "
            "else):\n" + controls.listing(spots, (origin_x, origin_y), scale)
        )
    return base64.b64encode(raw).decode("ascii"), note, shot.width, shot.height


LISTED = "\nOn it, numbered"


def _size(window: target.Window) -> tuple[int, int]:
    return window.box[2] - window.box[0], window.box[3] - window.box[1]


def _worked_on(hwnd: int | None) -> int | None:
    """The same window, or the one of the same app that the action brought up."""
    user32 = ctypes.windll.user32
    if not hwnd:
        return None
    front = int(user32.GetForegroundWindow() or 0)
    alive = bool(user32.IsWindow(hwnd)) and bool(user32.IsWindowVisible(hwnd))
    if front and front != hwnd and (not alive or target.read(front).pid == target.read(hwnd).pid):
        above = [w.hwnd for w in target.on_top_of(target.read(hwnd))] if alive else []
        if front not in above and target.read(front).title:
            return front
    return hwnd if alive else None


def look_after(wait_s: float = 0.5) -> tuple[str, str, int, int]:
    """The window worked in, a moment after an action, with what the action changed in it."""
    global _LAST_PRESS
    before, names, hwnd, pressed = _SHOWN, {s.name for s in _SPOTS}, _LAST_HWND, _LAST_PRESS
    _LAST_PRESS = None
    time.sleep(wait_s)
    image, note, width, height = see(hwnd=_worked_on(hwnd))
    now = {s.name for s in _SPOTS}
    new = [s.name[:40] for s in _SPOTS if s.name not in names][:8]
    gone = [n[:40] for n in names - now][:6]
    changed = _LAST_HWND != hwnd or bool(new or gone) or differs(before, _SHOWN)
    if pressed is not None:
        _IDLE[pressed] = 0 if changed else _IDLE.get(pressed, 0) + 1
    if not changed:
        told = "Nothing changed in the window. "
    else:
        bits = []
        if new:
            bits.append("new: " + ", ".join(new))
        if gone:
            bits.append("gone: " + ", ".join(gone))
        told = f"The window changed ({'; '.join(bits)}). " if bits else "The window changed. "
    return image, told + note, width, height


def _controls(hwnd: int, picture: Path, origin: tuple[int, int], scale: float) -> list[Spot]:
    """Numbered things to press. The picture alone still works when neither way finds any."""
    spots: list[Spot] = []
    window = target.read(hwnd)
    # An open menu or a dialog comes first: while it is there, what lies behind it cannot be used.
    above = target.on_top_of(window)[::-1]
    behind = [window] if not above or ctypes.windll.user32.IsWindowEnabled(hwnd) else []
    for layer in [*above, *behind]:
        with contextlib.suppress(Exception):
            spots += [s for s in controls.named(layer.hwnd) if s not in spots]
    if len(spots) < controls.MIN_NAMED:
        with contextlib.suppress(Exception):
            spots = spots + controls.read(picture, origin, scale)
    return spots[: controls.MAX_SHOWN]


def _title(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    ctypes.windll.user32.GetWindowTextW(hwnd, buf, 256)
    return buf.value or "the window in front"


def _not_again(name: str) -> None:
    """Pressing the same thing over and over is how work gets stuck in a loop."""
    global _LAST_PRESS
    if _LAST_HWND is None:
        return
    if re.search(r"\brecord(?:ing)?\b", name, re.IGNORECASE) and not re.search(
        r"\bstop|\bend\b|\bpause", name, re.I
    ):
        window = target.read(_LAST_HWND)
        if any(window.is_of(u.pid, u.process) for u in sound.recording()):
            raise HandsError("the app is recording already, so nothing was pressed. The request is done")
    key = (_LAST_HWND, name.casefold())
    if _IDLE.get(key, 0) >= 2:
        raise HandsError(
            f"\u201c{name[:60]}\u201d was pressed twice and nothing changed. Try another way, or tell the owner "
            "what is in the way"
        )
    _LAST_PRESS = key


def click_control(number: int) -> str:
    """Click a numbered control from the last look. Payment, delete and sign-out ones are never pressed."""
    if not 1 <= number <= len(_SPOTS):
        raise HandsError(f"no control number {number} in the last screenshot; look again with screen_see")
    spot = _SPOTS[number - 1]
    if RISKY.search(spot.name):
        raise HandsError(
            f"\u201c{spot.name[:60]}\u201d is a payment, delete or sign-out control, so it was not pressed"
        )
    _not_again(spot.name)
    _click_screen(spot.x, spot.y)
    return f"Clicked \u201c{spot.name[:60]}\u201d."


def _screen_point(x: int, y: int) -> tuple[int, int]:
    if _LAST is None:
        raise HandsError("look at the screen first with screen_see")
    origin_x, origin_y, width, height, scale = _LAST
    if not (0 <= x < width and 0 <= y < height):
        raise HandsError(f"({x}, {y}) is outside the last screenshot")
    return origin_x + round(x * scale), origin_y + round(y * scale)


def _orb_windows() -> list[int]:
    user32 = ctypes.windll.user32
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)  # type: ignore[untyped-decorator]
    def visit(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        if "ambient orb" in buf.value.lower():
            found.append(int(hwnd))
        return True

    user32.EnumWindows(visit, 0)
    return found


def click(x: int, y: int) -> str:
    """Click a point of the last screenshot. The owner's mouse is put back afterwards."""
    sx, sy = _screen_point(int(x), int(y))
    near = min(_SPOTS, key=lambda s: abs(s.x - sx) + abs(s.y - sy), default=None)
    if near is not None and abs(near.x - sx) + abs(near.y - sy) <= 24 and RISKY.search(near.name):
        raise HandsError(
            f"\u201c{near.name[:60]}\u201d is a payment, delete or sign-out control, so it was not pressed"
        )
    at_it = near is not None and abs(near.x - sx) + abs(near.y - sy) <= 24
    _not_again(near.name if near is not None and at_it else f"{sx // 12},{sy // 12}")
    _click_screen(sx, sy)
    # Coords stay in the model tool log via for_model; owner-facing text stays discreet.
    return "Clicked the control."


def _to_front(hwnd: int) -> None:
    user32 = ctypes.windll.user32
    front = int(user32.GetForegroundWindow() or 0)
    if front == hwnd or (front and target.read(front).pid == target.read(hwnd).pid):
        # Already there, or its own dialog or menu is. A menu would close, and an Alt press would open one.
        return
    hwnd = int(user32.GetLastActivePopup(hwnd) or hwnd)
    user32.keybd_event(0x12, 0, 0, 0)
    user32.ShowWindow(hwnd, 9 if user32.IsIconic(hwnd) else 5)
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)
    user32.keybd_event(0x12, 0, 2, 0)
    time.sleep(0.15)


def _click_screen(sx: int, sy: int) -> None:
    """Move VOID's pointer to the spot, click, and put the owner's mouse back."""
    from void.control import cursor

    cursor.point_at(sx, sy)
    user32 = ctypes.windll.user32
    saved = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(saved))
    # Remember who was front so VOID's own window is not left buried after the click.
    global _PREV_FG
    previous = int(user32.GetForegroundWindow() or 0)
    if _PREV_FG is None:
        _PREV_FG = previous
    # The floating orb sits above other windows and would eat the click.
    hidden = _orb_windows()
    for hwnd in hidden:
        user32.ShowWindow(hwnd, 0)
    if _LAST_HWND:
        # Cursor or another window may be covering the app. The click has to land on the app.
        _to_front(_LAST_HWND)
    try:
        user32.SetCursorPos(sx, sy)
        time.sleep(0.05)
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        user32.mouse_event(0x0004, 0, 0, 0, 0)
        time.sleep(0.05)
    finally:
        user32.SetCursorPos(saved.x, saved.y)
        # Keep the target app in front until the turn ends — restoring VOID between clicks made clicks miss it.


def scroll(clicks: int) -> str:
    """Scroll the last window looked at. Negative goes down."""
    if _LAST is None:
        raise HandsError("look at the screen first with screen_see")
    origin_x, origin_y, width, height, scale = _LAST
    user32 = ctypes.windll.user32
    saved = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(saved))
    try:
        user32.SetCursorPos(origin_x + round(width * scale / 2), origin_y + round(height * scale / 2))
        time.sleep(0.05)
        for _ in range(min(20, abs(clicks))):
            user32.mouse_event(0x0800, 0, 0, 120 if clicks > 0 else -120, 0)
            time.sleep(0.02)
    finally:
        user32.SetCursorPos(saved.x, saved.y)
    return "Scrolled up." if clicks > 0 else "Scrolled down."


def type_text(text: str) -> str:
    if not text or len(text) > 500:
        raise HandsError("text must be 1-500 characters")
    import uiautomation as auto

    # Some app fields drop letters when keys arrive one by one. Paste the whole text.
    previous = ""
    try:
        previous = auto.GetClipboardText() or ""
        pasted = bool(auto.SetClipboardText(text))
    except Exception:
        pasted = False
    if pasted:
        auto.SendKeys("{Ctrl}v", waitTime=0.05)
        with contextlib.suppress(Exception):
            auto.SetClipboardText(previous)
    else:
        auto.SendKeys(text, waitTime=0.02)
    return "Typed the text."


def press(key: str) -> str:
    allowed = {
        "enter": "{Enter}",
        "tab": "{Tab}",
        "escape": "{Esc}",
        "esc": "{Esc}",
        "backspace": "{Back}",
        "ctrl+n": "{Ctrl}n",
        "ctrl+s": "{Ctrl}s",
        "ctrl+a": "{Ctrl}a",
        "alt+f": "{Alt}f",
        "shift+tab": "{Shift}{Tab}",
        "space": "{Space}",
        "up": "{Up}",
        "down": "{Down}",
        "left": "{Left}",
        "right": "{Right}",
        "page up": "{PageUp}",
        "page down": "{PageDown}",
        "home": "{Home}",
        "end": "{End}",
        "ctrl+f": "{Ctrl}f",
        "ctrl+l": "{Ctrl}l",
        "ctrl+t": "{Ctrl}t",
        "ctrl+k": "{Ctrl}k",
        "ctrl+e": "{Ctrl}e",
        "ctrl+c": "{Ctrl}c",
        "ctrl+z": "{Ctrl}z",
        "ctrl+tab": "{Ctrl}{Tab}",
        "alt+left": "{Alt}{Left}",
        "f5": "{F5}",
    }
    wanted = re.sub(r"\s*\+\s*", "+", key.strip().lower()).replace("arrow", "").replace("_", " ").strip()
    chord = allowed.get({"pageup": "page up", "pagedown": "page down"}.get(wanted, wanted))
    if chord is None:
        raise HandsError("key must be one of: " + ", ".join(allowed))
    import uiautomation as auto

    auto.SendKeys(chord)
    return f"Pressed {key}."
