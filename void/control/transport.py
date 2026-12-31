"""Start, stop, pause and play in any app: find the button by the name the app gives it, press it, and check.

There is no script per app. Recorders, players and timers all name these buttons, and Windows itself knows whether an
app takes sound from a microphone or plays it. Success is only ever reported from that.
"""

from __future__ import annotations

import ctypes
import re
import time
from dataclasses import dataclass
from functools import partial

from void.control import desktop, sound, target
from void.control.desktop import DesktopError

NAMES: dict[str, tuple[str, ...]] = {
    "record": (
        "record",
        "start recording",
        "start record",
        "begin recording",
        "new recording",
        "rec",
        "start",
    ),
    "stop": (
        "stop",
        "stop recording",
        "stop playing",
        "stop playback",
        "end recording",
        "finish recording",
        "finish",
    ),
    "pause": ("pause", "pause recording", "pause playback"),
    "resume": ("resume", "resume recording", "continue", "continue recording", "pause", "play"),
    "play": ("play", "play recording", "play back", "playback"),
}
_STATE = re.compile(
    r"\s*\bbutton\b.*$|\s*\((?:[^()]*)\)\s*$|\s+(?:ctrl|alt|shift)\+.*$|[\x00-\x1f]", re.IGNORECASE
)
# A greeting that sits in front of an app after its start. Closing it decides nothing.
_GREETING = re.compile(r"\bwelcome\b|\btips?\b|what'?s\s+new|\bgetting\s+started\b", re.IGNORECASE)
_DISMISS = ("close", "ok", "got it", "skip", "dismiss", "done")
# These put a question off without answering it.
_LATER = ("remind me later", "ask me later", "maybe later", "not now", "later")
_CHECK_S = 5.0


class AppAsks(DesktopError):
    """The app shows a question that only the owner can answer."""

    def __init__(self, app: str, title: str, choices: list[str]) -> None:
        super().__init__(
            f"{app} asks something first: \u201c{title}\u201d ({', '.join(choices) or 'no buttons'})"
        )
        self.app, self.title, self.choices = app, title, choices


@dataclass(frozen=True)
class Outcome:
    done: bool
    control: str
    """The name of the button that was pressed. Empty when nothing had to be pressed."""
    how: str
    """What showed it, or what is wrong."""
    heard: sound.Use | None = None
    """For a recording: the microphone it uses, and how loud that is."""


def _plain(name: str) -> str:
    return _STATE.sub("", name).strip().casefold()


def pick(names: list[str], act: str) -> str | None:
    """The button that does this, among the names in a window. The first way of saying it wins."""
    plain = {_plain(n): n for n in reversed(names)}
    return next((plain[word] for word in NAMES[act] if word in plain), None)


def _held(names: list[str], before: list[str]) -> bool | None:
    """Whether the app shows itself as paused: the button stays down, or one to go on has taken its place."""
    for name in names:
        if _plain(name) in NAMES["pause"] and "pressed" in name.casefold():
            return "not pressed" not in name.casefold()
    now, then = ({_plain(n) for n in some} for some in (names, before))
    goes_on = {"resume", "resume recording", "continue", "continue recording"}
    if goes_on & (now ^ then):
        return bool(goes_on & now)
    return None


def _recording(window: target.Window, listen_s: float = 0.0) -> sound.Use | None:
    return next((u for u in sound.recording(listen_s) if window.is_of(u.pid, u.process)), None)


def _playing(window: target.Window) -> bool:
    return any(window.is_of(u.pid, u.process) for u in sound.playing())


def _window(app: str) -> target.Window:
    found = target.windows_of(app)
    if not found:
        raise DesktopError(f"{app} is not open")
    if found[0].minimised:
        ctypes.windll.user32.ShowWindow(found[0].hwnd, 4)  # Show it without taking the keyboard away.
        time.sleep(0.4)
        found = target.windows_of(app) or found
    return found[0]


def _first(words: tuple[str, ...], names: list[str]) -> str | None:
    return next((n for word in words for n in names if _plain(n) == word), None)


def _clear_the_way(app: str, window: target.Window) -> None:
    """Close greetings in front of the window, and put off what can wait. Any other question is for the owner."""
    for _ in range(6):
        blocked = not target.takes_input(window.hwnd)
        above = [w for w in target.on_top_of(window) if w.title and (blocked or _GREETING.search(w.title))]
        if not above:
            return
        dialog = above[-1]
        names = desktop.buttons(dialog.hwnd)
        words = (*_LATER, *(_DISMISS if _GREETING.search(dialog.title) else ()))
        done, _ = desktop.press_in(dialog.hwnd, partial(_first, words))
        if done is None:
            raise AppAsks(
                app, dialog.title[:80], [n for n in names if _plain(n) != "close" and len(n) <= 40][:5]
            )
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and target.shown(dialog.hwnd):
            time.sleep(0.1)


def answer(app: str, choice: str) -> str:
    """Press the owner's answer in the question an app shows."""
    window = _window(app)
    for dialog in reversed(target.on_top_of(window)):
        name, _ = desktop.press_in(dialog.hwnd, partial(_first, (_plain(choice),)))
        if name is not None:
            time.sleep(0.8)
            return f"Pressed \u201c{name}\u201d in {app}"
    raise DesktopError(f"{app} does not show \u201c{choice[:40]}\u201d any more")


def do(app: str, act: str) -> Outcome:
    """Press what does `act` in the app and wait until Windows shows that it happened."""
    window = _window(app)
    _clear_the_way(app, window)
    was_recording, was_playing = _recording(window), _playing(window)
    if act == "record" and was_recording:
        return Outcome(True, "", "it was recording already", _recording(window, 1.0))
    heard = was_recording is not None or was_playing
    moved = heard if act == "record" or (act == "stop" and heard) else desktop.moves(window.hwnd)
    if act == "stop" and not (heard or moved):
        return Outcome(True, "", "nothing was running in it")
    try:
        control, names = desktop.press_in(window.hwnd, lambda names: pick(names, act))
    except DesktopError:
        # A window that is still building itself refuses now and then.
        time.sleep(0.6)
        window = _window(app)
        control, names = desktop.press_in(window.hwnd, lambda names: pick(names, act))
    if control is None:
        raise DesktopError(f"{app} shows no button for that")
    deadline = time.monotonic() + _CHECK_S
    while time.monotonic() < deadline:
        time.sleep(0.15)
        now = _recording(window)
        if act == "record" and now:
            return Outcome(True, control, "Windows shows it recording", _recording(window, 1.2))
        if act == "stop" and heard:
            if not now and not _playing(window):
                return Outcome(True, control, "Windows shows that it stopped")
            continue
        if act == "play" and _playing(window):
            return Outcome(True, control, "sound is playing from it")
        if act in ("pause", "resume") and _held(desktop.buttons(window.hwnd), names) is (act == "pause"):
            return Outcome(True, control, "its pause button shows it")
        if act in ("stop", "pause") and moved and not desktop.moves(window.hwnd):
            return Outcome(True, control, "nothing moves in it any more")
        if act in ("resume", "play") and not moved and desktop.moves(window.hwnd):
            return Outcome(True, control, "it is running again")
    return Outcome(
        False, control, f"\u201c{_plain(control)}\u201d was pressed, but Windows does not show the result"
    )
