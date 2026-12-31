"""Stepping aside for games, and telling about notifications without telling what they say."""

import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from services.api.companion import Companion, Preferences, agreed, announcement
from void.agents.factory import KNOWN_TOOLS
from void.control import activity, notices
from void.control.activity import LoadWatch
from void.control.notices import Notice, NoticeText
from void.personal.profile import learn_address
from void.runtime.toolbox import Toolbox
from void.settings import Settings

SECRET = "the surprise party is at eight"


async def test_auto_low_power_waits_out_the_boot_spike(tmp_path: Path) -> None:
    class Voice:
        engaged = False
        low = False

        async def set_low_power(self, on: bool) -> None:
            self.low = on

        async def ask(self, question: str) -> str | None:
            return None

        async def speak(self, text: str) -> None:
            return None

    class Writer:
        async def write(self, _tx: object) -> None:
            return None

    voice = Voice()
    companion = Companion(Writer(), Settings(data_dir=tmp_path), voice, object(), lambda: 0)  # type: ignore[arg-type]
    companion._watch.busy = True
    companion._watch.app = "game.exe"
    # Right after start: GPU spikes from the desktop must not unload the model.
    await companion._apply_power()
    assert not companion.low_power and not voice.low
    companion._started_at -= 120
    await companion._apply_power()
    assert companion.low_power and voice.low


def test_a_game_is_noticed_and_a_short_peak_is_not() -> None:
    watch = LoadWatch()
    assert not watch.update("chrome.exe", 80, False, 0)
    assert not watch.update("chrome.exe", 5, False, 4)
    assert not watch.update("game.exe", 90, False, 10)
    assert watch.update("game.exe", 90, False, 19)
    assert watch.app == "game.exe"
    # A loading screen is not the end of the game.
    assert watch.update("game.exe", 3, False, 30) and watch.update("game.exe", 90, False, 40)
    assert watch.update(None, 0, False, 50)
    assert not watch.update(None, 0, False, 96)
    assert not watch.update(None, 0, True, 100) and watch.update(None, 0, True, 109)


@pytest.mark.parametrize("answer", ["Yes.", "Yeah, go ahead", "sure", "Who is it?"])
def test_a_clear_yes_opens_a_notification(answer: str) -> None:
    assert agreed(answer)


@pytest.mark.parametrize("answer", [None, "", "No.", "not now, okay", "Don't read it", "the weather is nice"])
def test_anything_else_keeps_it_private(answer: str | None) -> None:
    assert not agreed(answer)


def test_the_announcement_names_the_app_only() -> None:
    # A PC whose owner never said how to be addressed.
    assert announcement("Steam", 1, False) == "There is a notification from Steam. Shall I read it?"
    learn_address("call me sir")
    assert (
        announcement("WhatsApp", 1, True)
        == "Sir, you have a message on WhatsApp. Shall I tell you who it is from?"
    )
    assert "3 new messages on WhatsApp" in announcement("WhatsApp", 3, True)
    assert announcement("Steam", 1, False) == "Sir, there is a notification from Steam. Shall I read it?"


class _Voice:
    engaged = False

    def __init__(self, *answers: str | None) -> None:
        self.answers, self.said = list(answers), []  # type: ignore[var-annotated]

    async def ask(self, question: str) -> str | None:
        self.said.append(question)
        return self.answers.pop(0)

    async def speak(self, text: str) -> None:
        self.said.append(text)


class _Writer:
    def __init__(self) -> None:
        self.events: list[Any] = []

    async def write(self, _tx: Any) -> None:
        return None


@pytest.fixture
def whatsapp(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """One message from Asha on WhatsApp. Returns the ids that were read."""
    read: list[int] = []

    def open_(notice_id: int) -> NoticeText:
        read.append(notice_id)
        return NoticeText("WhatsApp", "Asha", SECRET)

    monkeypatch.setattr(notices, "access", lambda: "allowed")
    monkeypatch.setattr(notices, "current", lambda: [Notice(7, "WhatsApp", True, datetime.now(UTC))])
    monkeypatch.setattr(notices, "read", open_)
    return read


def _companion(tmp_path: Path, voice: Any) -> Companion:
    return Companion(_Writer(), Settings(data_dir=tmp_path), voice, object(), lambda: 0)  # type: ignore[arg-type]


async def test_who_and_what_are_told_only_after_a_yes_to_each(tmp_path: Path, whatsapp: list[int]) -> None:
    waiting = notices.current()
    for answers, expected_reads in (((None,), 0), (("No",), 0), (("Yes", "No"), 1), (("Yes", "Yes"), 1)):
        whatsapp.clear()
        voice = _Voice(*answers)
        await _companion(tmp_path, voice)._tell(waiting)
        spoken = " ".join(voice.said)
        assert len(whatsapp) == expected_reads
        assert ("Asha" in spoken) == (answers[0] == "Yes")
        assert (SECRET in spoken) == (answers == ("Yes", "Yes"))


async def test_an_answer_it_did_not_understand_is_asked_for_again_once(
    tmp_path: Path, whatsapp: list[int]
) -> None:
    waiting = notices.current()
    voice = _Voice("the weather is nice", "Yes, read it")
    await _companion(tmp_path, voice)._tell(waiting)
    # "Read it" wants all of it, without another question.
    assert whatsapp == [7] and "Asha" in voice.said[-1] and SECRET in voice.said[-1]
    whatsapp.clear()
    voice = _Voice("the weather is nice", "bananas")
    await _companion(tmp_path, voice)._tell(waiting)
    assert whatsapp == [] and len(voice.said) == 2


async def test_who_is_it_from_is_answered_at_once_in_the_conversation(
    tmp_path: Path, whatsapp: list[int]
) -> None:
    companion = _companion(tmp_path, _Voice(None))
    companion._access = "allowed"
    companion._notices = {n.id: n for n in notices.current()}
    # Nobody has to say "notification" after it was told about one. Not answering then is no reason to forget it.
    await companion._tell(notices.current())
    told = await companion.about_notice("who is it from?")
    assert told is not None and "Asha" in told[0] and SECRET not in told[0] and told[1] == 7
    assert SECRET in await companion.read_notice(7)
    read = await companion.about_notice("read my last WhatsApp message")
    assert read is not None and SECRET in read[0] and "Asha" in read[0] and read[1] is None
    everything = await companion.about_notice("read my notifications")
    assert everything is not None and "WhatsApp" in everything[0] and SECRET in everything[0]
    # In a chat that went on meanwhile, "it" is what they were talking about.
    assert await companion.about_notice("read it", since=time.monotonic() + 1) is None
    for other in ("write a message to Sam", "what does this error message mean", "who is the president?"):
        assert await companion.about_notice(other) is None
    companion._notices = {}
    assert await companion.about_notice("read my notifications") == (
        "There are no notifications waiting.",
        None,
    )


async def test_old_notifications_are_not_news_and_status_has_no_text(
    tmp_path: Path, whatsapp: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in (("locked", False), ("in_a_call", False), ("shell_state", 5)):
        monkeypatch.setattr(activity, name, lambda value=value: value)
    voice = _Voice(None)
    companion = _companion(tmp_path, voice)
    await companion._look()
    assert companion._asking is None and [n.app for n in companion.status().notices] == ["WhatsApp"]
    now = datetime.now(UTC)
    monkeypatch.setattr(notices, "current", lambda: [Notice(i, "WhatsApp", True, now) for i in (7, 8, 9)])
    monkeypatch.setattr(activity, "in_a_call", lambda: True)
    await companion._look()
    companion._speak_next()
    assert companion._asking is None, "nothing is said during a call"
    monkeypatch.setattr(activity, "in_a_call", lambda: False)
    companion._speak_next()
    assert companion._asking is not None
    await companion._asking
    assert voice.said == [announcement("WhatsApp", 2, True)] and whatsapp == []
    assert SECRET not in companion.status().model_dump_json()


async def test_notifications_wait_until_the_conversation_ends(
    tmp_path: Path, whatsapp: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in (("locked", False), ("in_a_call", False), ("shell_state", 5)):
        monkeypatch.setattr(activity, name, lambda value=value: value)
    voice = _Voice(None)
    voice.engaged = True
    companion = _companion(tmp_path, voice)
    await companion._look()
    now = datetime.now(UTC)
    monkeypatch.setattr(notices, "current", lambda: [Notice(11, "WhatsApp", True, now)])
    await companion._look()
    companion._speak_next()
    assert companion._asking is None and "WhatsApp" in companion._waiting
    voice.engaged = False
    companion._speak_next()
    assert companion._asking is not None
    await companion._asking
    assert voice.said == [announcement("WhatsApp", 1, True)]


async def test_preferences_survive_and_low_power_picks_the_small_model(tmp_path: Path) -> None:
    class Voice(_Voice):
        low = False

        async def set_low_power(self, on: bool) -> None:
            self.low = on

    voice = Voice()
    companion = _companion(tmp_path, voice)
    assert companion.model_for("ollama/qwen3:14b", spoken=False) == "ollama/qwen3:14b"
    assert companion.model_for("ollama/qwen3:14b", spoken=True) == "ollama/gemma4:12b"
    out = await companion.change(Preferences(power="low", announce=False))
    assert out.low_power and voice.low and companion.model_for("ollama/gemma4:12b", True) == "ollama/qwen3:8b"
    assert _companion(tmp_path, voice).preferences == Preferences(power="low", announce=False)


def _offered(box: Toolbox) -> set[str]:
    return {s["function"]["name"] for s in box.specs()}


def test_notification_text_is_read_only_when_asked_for_and_then_nothing_goes_online(
    tmp_path: Path, whatsapp: list[int]
) -> None:
    assert "check_notifications" not in _offered(Toolbox(tmp_path, "Who won the match?"))
    assert not Toolbox(tmp_path, "Who won the match?").run("check_notifications", {}).verified
    counted = Toolbox(tmp_path, "Any notifications?").run("check_notifications", {})
    assert "WhatsApp: 1" in counted.for_model and SECRET not in counted.for_model and whatsapp == []
    box = Toolbox(tmp_path, "Read my WhatsApp messages")
    result = box.run("check_notifications", {})
    assert SECRET in result.for_model and SECRET not in result.summary + str(result.detail)
    assert "web_search" not in _offered(box)
    refused = box.run("web_search", {"query": SECRET})
    assert not refused.verified and "online" in refused.summary


def test_specialists_never_get_notifications() -> None:
    assert "check_notifications" not in KNOWN_TOOLS


@pytest.mark.parametrize(
    ("program", "own"),
    [
        ("engines/pictures/v1/sd-server.exe", True),
        ("games/tank.exe", False),
    ],
)
def test_the_picture_engine_is_not_taken_for_a_game(
    program: str, own: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Process:
        def __init__(self, pid: int) -> None:
            self.pid = pid

        def name(self) -> str:
            return Path(program).name

        def exe(self) -> str:
            return str(tmp_path / program)

    monkeypatch.setattr(activity, "get_settings", lambda: Settings(data_dir=tmp_path))
    monkeypatch.setattr("psutil.Process", Process)
    assert activity.others({-5: 90.0}) == ((None, 0.0) if own else ("tank.exe", 90.0))


def test_a_moving_wallpaper_is_not_taken_for_a_game(monkeypatch: pytest.MonkeyPatch) -> None:
    names = {-5: "webview.exe", -6: "tank.exe"}

    class Process:
        def __init__(self, pid: int) -> None:
            self.pid = pid

        def name(self) -> str:
            return names[self.pid]

        def exe(self) -> str:
            return f"C:/Games/{names[self.pid]}"

    monkeypatch.setattr("psutil.Process", Process)
    used = {-5: 60.0, -6: 40.0}
    assert activity.others(used, {-5: 330e6}) == (None, 0.0)
    assert activity.others(used, {-5: 330e6, -6: 3e9}) == ("tank.exe", 40.0)
    # Where Windows does not tell who holds the memory, the busiest one counts as before.
    assert activity.others(used, None) == ("webview.exe", 60.0)
