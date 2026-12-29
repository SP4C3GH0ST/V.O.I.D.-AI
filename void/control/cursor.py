"""VOID's own on-screen pointer. It shows where VOID is working and does not move the owner's mouse."""

from __future__ import annotations

import queue
import threading

_lock = threading.Lock()
_cmds: queue.Queue[tuple[object, ...]] = queue.Queue()
_started = False
_pointer: dict[str, int] = {"x": 40, "y": 40}


def point_at(x: int, y: int, label: str = "VOID") -> None:
    """Move VOID's own pointer to a screen position. The owner's mouse is not moved."""
    _pointer["x"], _pointer["y"] = int(x), int(y)
    _ensure()
    _cmds.put(("show", int(x), int(y), label))


def hide() -> None:
    """Take the pointer off the screen when the turn is over."""
    if _started:
        _cmds.put(("hide",))


def point_at_window(title_part: str) -> None:
    """Put VOID's pointer on the named window."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found = wintypes.HWND()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)  # type: ignore[untyped-decorator]
    def visit(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        if title_part.lower() in buf.value.lower():
            found.value = hwnd
            return False
        return True

    user32.EnumWindows(visit, 0)
    if not found.value:
        return
    rect = wintypes.RECT()
    user32.GetWindowRect(found.value, ctypes.byref(rect))
    point_at((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)


def _ensure() -> None:
    global _started
    with _lock:
        if _started:
            return
        _started = True
        threading.Thread(target=_run, daemon=True, name="void-cursor").start()


def _run() -> None:
    """Own the Tk window on one thread and keep it alive between moves."""
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.attributes("-transparentcolor", "black")
    root.configure(bg="black")
    canvas = tk.Canvas(root, width=118, height=42, bg="black", highlightthickness=0)
    canvas.pack()
    # Gold pointer with a dark edge, plus a small VOID mark — not a plain circle.
    canvas.create_polygon(
        4,
        3,
        4,
        30,
        12,
        23,
        17,
        36,
        22,
        34,
        16,
        21,
        28,
        21,
        fill="#1a1408",
        outline="#1a1408",
    )
    canvas.create_polygon(
        6,
        5,
        6,
        27,
        13,
        21,
        18,
        33,
        21,
        32,
        16,
        20,
        26,
        20,
        fill="#f3d27a",
        outline="#fff4cc",
    )
    caption = canvas.create_text(
        36, 16, text="VOID", fill="#f3d27a", anchor="w", font=("Segoe UI", 11, "bold")
    )
    pos = [float(_pointer["x"]), float(_pointer["y"])]
    target = [float(_pointer["x"]), float(_pointer["y"])]
    visible = False

    def pump() -> None:
        nonlocal visible
        try:
            while True:
                cmd = _cmds.get_nowait()
                kind = cmd[0]
                if kind == "show":
                    _, x, y, label = cmd
                    target[0], target[1] = float(str(x)), float(str(y))
                    canvas.itemconfigure(caption, text=str(label))
                    if not visible:
                        pos[0], pos[1] = target[0], target[1]
                        root.attributes("-topmost", True)
                        root.deiconify()
                        visible = True
                elif kind == "hide":
                    root.withdraw()
                    root.geometry("118x42+-32000+-32000")
                    visible = False
        except queue.Empty:
            pass
        if visible:
            pos[0] += (target[0] - pos[0]) * 0.35
            pos[1] += (target[1] - pos[1]) * 0.35
            if abs(target[0] - pos[0]) < 1 and abs(target[1] - pos[1]) < 1:
                pos[0], pos[1] = target[0], target[1]
            # Monitors above or left of the primary have negative coordinates. Do not clamp them to 0.
            root.geometry(f"118x42+{int(pos[0]) - 4}+{int(pos[1]) - 4}")
        root.after(16, pump)

    pump()
    root.mainloop()
