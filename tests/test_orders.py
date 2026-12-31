"""Record, stop, pause and play in an app: understood without a model, done once, and only believed from Windows."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from services.api.dialogue import Dialogue
from tests.test_assistant_runtime import _reply, _run
from void.control import access, apps, desktop, hands, sound, target, transport
from void.control.sound import Use
from void.control.target import Window
from void.runtime import orders
from void.runtime.base import Completed, ToolStarted
from void.runtime.orders import PAUSE, PLAY, RECORD, RESUME, STOP, Order, requested_order
from void.runtime.pc_intent import requested_pc_tools
from void.runtime.toolbox import Toolbox

APPS = {"audacity": "Audacity", "sound recorder": "Sound Recorder", "obs": "OBS Studio"}
WINDOW = Window(7, "Audacity", "Audacity.exe", 70, (0, 0, 1000, 700))
VIRTUAL = Use("Audacity.exe", 70, "Virtual cable", 0.0)
REAL = Use("Audacity.exe", 70, "Desk microphone", 0.2)


@pytest.mark.parametrize(
    ("said", "order"),
    [
        (
            "Listen. I want you to open Audacity and on it start recording a track.",
            Order(RECORD, "Audacity", True),
        ),
        (
            "open audacity, start recording, then export it as mp3",
            Order(RECORD, "Audacity", True, "export it as mp3"),
        ),
        ("Record my voice in Audacity now", Order(RECORD, "Audacity", True)),
        (
            "Can you open the Sound Recorder app and record something for me?",
            Order(RECORD, "Sound Recorder", True),
        ),
        ("stop the recording", Order(STOP)),
        ("Okay, stop the recordig please", Order(STOP)),
        ("end the recording in sound recorder", Order(STOP, "Sound Recorder")),
        ("pause the recording", Order(PAUSE)),
        ("continue recording", Order(RESUME)),
        ("play it back", Order(PLAY)),
    ],
)
def test_an_order_is_understood(said: str, order: Order) -> None:
    assert requested_order(said, lambda name: APPS.get(name.lower())) == order


@pytest.mark.parametrize(
    "said",
    [
        "stop",
        "stop talking",
        "how do I start recording in Audacity?",
        "record temperatures this summer",
        "play a track on youtube music",
        "open spotify and play a song",
        "did you stop the recording?",
        "start recording in Photoshop",
    ],
)
def test_other_sentences_are_left_alone(said: str) -> None:
    assert requested_order(said, lambda name: APPS.get(name.lower())) is None


def test_stop_means_the_app_that_records_whoever_started_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(apps, "_KNOWN", (float("inf"), {"Notepad": "n", "Audacity": r"x\Audacity.exe"}))
    monkeypatch.setattr(target, "windows_of", lambda app: [WINDOW] if app == "Audacity" else [])
    own = Use("VOID.exe", 5, "Desk microphone", 0.1)
    monkeypatch.setattr(sound, "_seen", lambda _flow, _s: [own, REAL])
    assert orders.on_this_pc("stop the recording") == Order(STOP, "Audacity")
    # Nothing records: the app V.O.I.D. last worked in, and without one a plain answer.
    monkeypatch.setattr(sound, "_seen", lambda _flow, _s: [own])
    assert orders.on_this_pc("stop the recording") == Order(STOP)
    assert orders.on_this_pc("stop the track") is None and orders.on_this_pc("play it back") is None
    target.work_in("Audacity")
    assert orders.on_this_pc("play it back") == Order(PLAY, "Audacity")
    assert orders.on_this_pc("start a screen recording") is None


def test_the_button_is_found_by_the_name_the_app_gives_it() -> None:
    audacity = [
        "Pause Button not pressed",
        "Play Button not pressed",
        "Stop",
        "Skip to Start",
        "Record",
        "Record Meter",
    ]
    assert [transport.pick(audacity, a) for a in ("record", "stop", "pause", "play")] == [
        "Record",
        "Stop",
        "Pause Button not pressed",
        "Play Button not pressed",
    ]
    assert (
        transport.pick(["Settings", "Start recording (Ctrl + R)"], "record") == "Start recording (Ctrl + R)"
    )
    assert transport.pick(["Delete recording", "Recordings"], "record") is None


class Recorder:
    """A made-up recorder: what it shows, and what Windows says about it."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *, works: bool = True, use: Use = REAL) -> None:
        self.on, self.pressed, self.works, self.use = False, [], works, use  # type: ignore[var-annotated]
        self.open, self.starts = False, 0
        self.dialogs: list[tuple[str, list[str]]] = []
        monkeypatch.setattr(apps, "_KNOWN", (float("inf"), {"Audacity": r"x\Audacity.exe", "Notepad": "n"}))
        monkeypatch.setattr(apps, "installed", lambda: {"Audacity": r"x\Audacity.exe"})
        monkeypatch.setattr(apps, "_shell_open", self._start)
        monkeypatch.setattr(apps, "_STARTED", {})
        monkeypatch.setattr("void.control.cursor.point_at_window", lambda _title: None)
        monkeypatch.setattr(
            target, "windows_of", lambda app: [WINDOW] if self.open and app == "Audacity" else []
        )
        monkeypatch.setattr(target, "settled", lambda *_a, **_k: WINDOW)
        monkeypatch.setattr(
            target, "on_top_of", lambda _w: [Window(8, t, "a", 70, WINDOW.box) for t, _ in self.dialogs]
        )
        monkeypatch.setattr(target, "takes_input", lambda _hwnd: not self.dialogs)
        monkeypatch.setattr(target, "shown", lambda _hwnd: False)
        monkeypatch.setattr(sound, "_seen", lambda flow, _s: [self.use] if self.on and flow == 1 else [])
        monkeypatch.setattr(desktop, "buttons", self._names)
        monkeypatch.setattr(desktop, "press_in", self._press)
        monkeypatch.setattr(desktop, "moves", lambda _hwnd: self.on)
        monkeypatch.setattr(transport, "_CHECK_S", 0.4)
        monkeypatch.setattr(access, "may_open", lambda _app: (True, ""))
        monkeypatch.setattr(access, "block_interrupt", lambda: False)

    def _start(self, _target: str) -> None:
        self.starts += 1
        self.open = True

    def _names(self, hwnd: int) -> list[str]:
        return self.dialogs[-1][1] if hwnd == 8 else ["Stop", "Record"]

    def _press(self, hwnd: int, choose: Any) -> tuple[str | None, list[str]]:
        names = self._names(hwnd)
        if (name := choose(names)) is not None:
            self.pressed.append(name)
            if hwnd == 8:
                self.dialogs.pop()
            elif self.works:
                self.on = name == "Record"
        return name, names


async def test_the_app_is_opened_once_and_recorded_in_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pc = Recorder(monkeypatch)
    pc.dialogs = [("Welcome to Audacity!", ["OK", "Close"]), ("New version", ["Install", "Remind me later"])]
    said = "Listen. I want you to open Audacity and on it start recording a track."
    chunks, bodies = await _run(tmp_path, lambda _n, _b: _reply("not needed"), text=said)
    assert bodies == [], "no model is needed for this"
    assert pc.starts == 1 and pc.pressed == ["Remind me later", "Close", "Record"] and pc.on
    assert isinstance(chunks[-1], Completed) and chunks[-1].text.startswith("Audacity is recording now")
    # Asked again, it neither starts a second one nor presses the button again.
    await _run(tmp_path, lambda _n, _b: _reply("not needed"), text="start recording in Audacity")
    assert pc.starts == 1 and pc.pressed.count("Record") == 1 and pc.on
    chunks, bodies = await _run(tmp_path, lambda _n, _b: _reply("not needed"), text="Stop the recording.")
    assert bodies == [] and not pc.on and chunks[-1].text.startswith("Stopped")
    chunks, _ = await _run(tmp_path, lambda _n, _b: _reply("not needed"), text="Stop the recording.")
    assert chunks[-1].text.startswith("Nothing is running in Audacity") and pc.pressed.count("Stop") == 1


async def test_a_silent_microphone_is_told_and_can_be_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    Recorder(monkeypatch, use=VIRTUAL)
    chunks, _ = await _run(tmp_path, lambda _n, _b: _reply(""), text="open Audacity and start recording")
    done = chunks[-1]
    assert isinstance(done, Completed) and "no sound comes from \u201cVirtual cable\u201d" in done.text
    assert "\u201cDesk microphone\u201d" in done.text and done.extra["dialogue"]["kind"] == "offer"
    again = done.extra["dialogue"]["ask"]
    assert "Desk microphone" in again and orders.on_this_pc(again) is None
    assert Toolbox(tmp_path, again)._screen_offered, "the switch itself is work on the screen"


async def test_a_real_question_of_the_app_goes_to_the_owner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pc = Recorder(monkeypatch)
    pc.dialogs = [("Crash recovery", ["Discard", "Recover", "Close"])]
    chunks, bodies = await _run(tmp_path, lambda _n, _b: _reply(""), text="open Audacity and start recording")
    done = chunks[-1]
    assert bodies == [] and pc.pressed == [] and isinstance(done, Completed)
    assert "Crash recovery" in done.text and done.extra["options"] == ["Discard", "Recover"]
    again = orders.answered("Audacity", "Recover", "record")
    chunks, _ = await _run(tmp_path, lambda _n, _b: _reply(""), text=again)
    ended = chunks[-1]
    assert pc.pressed == ["Recover", "Record"] and pc.on
    assert isinstance(ended, Completed) and "recording now" in ended.text


async def test_the_answer_to_that_question_is_the_order_again() -> None:
    talk = Dialogue(None, None, None)  # type: ignore[arg-type]
    asks = {"kind": "app_asks", "app": "Audacity", "act": "record", "choices": ["Discard", "Recover them"]}
    for said, picked in (
        ("recover them", "Recover them"),
        ("the second one", "Recover them"),
        ("Discard!", "Discard"),
    ):
        answer = await talk._answer(asks, said, "")
        assert answer is not None and answer.ask == orders.answered("Audacity", picked, "record"), said
    left = await talk._answer(asks, "no, leave it", "boss")
    assert left is not None and left.reply is not None and left.reply.text == "Very good, boss."
    assert await talk._answer(asks, "what is the time?", "") is None

    offer = {"kind": "offer", "ask": "Switch the microphone"}
    yes, no = await talk._answer(offer, "yes please", ""), await talk._answer(offer, "no", "")
    assert yes is not None and yes.ask == "Switch the microphone"
    assert no is not None and no.reply is not None
    assert await talk._answer(offer, "what is the time?", "") is None
    # What was set beside the message box is still set after the yes.
    set_so = {"kind": "picture", "model": "krea2-turbo"}
    yes = await talk._answer(offer | {"make": set_so}, "yes", "")
    assert yes is not None and yes.make == set_so


async def test_what_windows_does_not_show_is_not_claimed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pc = Recorder(monkeypatch, works=False)
    monkeypatch.setattr(hands, "see", lambda *_a, **_k: ("", "Screenshot of Audacity.", 10, 10))
    monkeypatch.setattr(hands, "end_session", lambda: None)
    chunks, bodies = await _run(
        tmp_path, lambda _n, _b: _reply("It does not react."), text="record in Audacity"
    )
    assert pc.pressed == ["Record"]
    assert "The quick way did not work" in bodies[0]["messages"][-1]["content"]
    assert not any("recording now" in c.text for c in chunks if isinstance(c, Completed))
    assert next(c.tool for c in chunks if isinstance(c, ToolStarted)) == "app_control"


def test_a_slow_start_is_waited_for_and_not_repeated(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[str] = []
    monkeypatch.setattr(apps, "installed", lambda: {"Audacity": r"x\Audacity.exe"})
    monkeypatch.setattr(apps, "_shell_open", started.append)
    monkeypatch.setattr(apps, "_STARTED", {})
    monkeypatch.setattr("void.control.cursor.point_at_window", lambda _title: None)
    # Another program opens a window meanwhile. That is not Audacity.
    monkeypatch.setattr(apps, "list_visible_windows", lambda: [{"title": "Chat", "process": "chat.exe"}])
    assert apps.open_app("audacity", "open audacity", timeout_s=0.3) == ("Audacity", False)
    assert apps.open_app("audacity", "open audacity", timeout_s=0.3) == ("Audacity", False)
    assert len(started) == 1, "it is still coming up"
    monkeypatch.setattr(target, "windows_of", lambda _app: [WINDOW])
    assert apps.open_app("audacity", "open audacity") == ("Audacity", True) and len(started) == 1


def test_the_same_dead_button_is_not_pressed_over_and_over(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hands, "_LAST_HWND", 7)
    monkeypatch.setattr(hands, "_IDLE", {(7, "apply"): 2})
    with pytest.raises(hands.HandsError, match="pressed twice and nothing changed"):
        hands._not_again("Apply")
    hands._not_again("Next")
    # A recorder that runs is not touched again: that would stop it, or start a second track.
    monkeypatch.setattr(target, "read", lambda _hwnd: WINDOW)
    monkeypatch.setattr(sound, "_seen", lambda _flow, _s: [REAL])
    with pytest.raises(hands.HandsError, match="recording already"):
        hands._not_again("Record")
    hands._not_again("Stop recording")


def test_the_app_just_worked_in_stays_within_reach(tmp_path: Path) -> None:
    def names(box: Toolbox) -> set[str]:
        return {s["function"]["name"] for s in box.specs()}

    assert "screen_see" not in names(Toolbox(tmp_path, "Save it as an mp3"))
    later = Toolbox(tmp_path, "Save it as an mp3", place="Audacity")
    assert {"screen_see", "screen_click_at", "app_control"} <= names(later)
    assert later._screen_focus() == "Audacity" and not later._screen_asked


def test_a_stopped_turn_starts_nothing_more(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    looked: list[str] = []
    monkeypatch.setattr(hands, "see", lambda *_a, **_k: looked.append("see"))
    box = Toolbox(tmp_path, "click the button on the screen")
    box.stop()
    assert not box.run("screen_see", {}).verified and looked == []


def test_remember_is_no_question_about_the_hardware(tmp_path: Path) -> None:
    said = (
        "I want you to remember in your memory. Remember that I like that if you use the existing open tabs instead of "
        "opening new tabs for any task or opening new windows for any task."
    )
    assert requested_pc_tools(said) == []
    for asked in ("how much memory does this PC have?", "what's on this pc", "show me my PC specs"):
        assert "pc_inventory" in requested_pc_tools(asked), asked
        box = Toolbox(tmp_path, asked, forced=requested_pc_tools(asked))
        assert "pc_inventory" in {s["function"]["name"] for s in box.specs()}, (
            "what is called must also be allowed"
        )


def test_a_tool_that_does_not_belong_here_is_no_breakdown(tmp_path: Path) -> None:
    refused = Toolbox(tmp_path, "tell me a joke").run("pc_inventory", {})
    assert not refused.verified and "not part of this request" in refused.for_model
