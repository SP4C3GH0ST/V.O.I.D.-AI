"""How V.O.I.D. opens and closes a conversation."""

from __future__ import annotations

import random
from datetime import datetime
from pathlib import Path

import pytest

from void.personal import profile
from void.runtime import greeting


@pytest.mark.parametrize(
    ("hour", "heading", "hello"),
    [
        (6, "What's on your mind this morning?", "Good morning, sir."),
        (13, "What's on your mind this afternoon?", "Good afternoon, sir."),
        (18, "What's on your mind this evening?", "Good evening, sir."),
        (23, "What's on your mind tonight?", "Good evening, sir."),
        (3, "What's on your mind tonight?", "Good evening, sir."),
    ],
)
def test_the_hour_decides_the_words(hour: int, heading: str, hello: str) -> None:
    now = datetime(2026, 12, 30, hour, 10)
    assert greeting.heading(now) == heading
    assert greeting.hello(now, "sir") == hello


def test_without_a_form_of_address_none_is_invented() -> None:
    assert greeting.hello(datetime(2026, 12, 30, 9)) == "Good morning."


def test_a_line_is_short_and_does_not_come_back_at_once() -> None:
    now, rng = datetime(2026, 12, 30, 9), random.Random(4)  # noqa: S311
    used: list[str] = []
    for _ in range(8):
        used.append(greeting.line(now, used, rng))
    assert len(set(used)) == 8
    assert all(len(said) <= 80 for said in used)


@pytest.mark.parametrize(
    "said",
    [
        "that will be all",
        "That'll be all, thank you.",
        "ok thanks, that's all for now",
        "stop",
        "we're done here",
        "nothing else, sir",
        "no, that's it",
        "shut up",
        "goodbye void",
        "alright, good night",
        "I'm good thanks",
    ],
)
def test_the_end_of_a_conversation_is_heard(said: str) -> None:
    assert greeting.closing(said), said


@pytest.mark.parametrize(
    "said",
    [
        "stop the music",
        "no thanks to him we are late",
        "never mind the rain, is it warm",
        "nothing works, help",
        "thanks",
        "is that all it does?",
        "that's all wrong, fix it",
        "thanks, now open spotify",
        "what else is there",
        "enough about that, tell me about solar",
        "good, continue",
        "I'm done with the report, now email it",
    ],
)
def test_a_request_is_not_an_ending(said: str) -> None:
    for refusal in ("no thanks", "No, thank you.", "never mind", "nothing, thanks", "no need"):
        assert greeting.closing(refusal), refusal
    assert not greeting.closing(said), said


@pytest.fixture
def own_profile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VOID_PERSONAL_DIR", str(tmp_path))
    profile.clear_cache()


@pytest.mark.parametrize(
    ("said", "address"),
    [
        ("call me boss", "boss"),
        ("From now on, address me as Captain.", "Captain"),
        ("Please call me sir from now on", "sir"),
        ("remember to call me doctor smith", "doctor smith"),
        ("The owner wants to be called chief", "chief"),
        ("you can refer to me as Commander", "Commander"),
    ],
)
def test_the_form_of_address_is_learned(own_profile: None, said: str, address: str) -> None:
    assert profile.learn_address(said) == address
    assert profile.address() == address


@pytest.mark.parametrize(
    "said",
    [
        "call me later",
        "call me back when you are done",
        "don't call me an idiot",
        "why do you call me sir?",
        "call me when the oven is ready",
        "what should I call it",
        "call me at nine",
    ],
)
def test_other_calls_do_not_change_it(own_profile: None, said: str) -> None:
    assert profile.learn_address(said) is None
    assert profile.address() == ""


def test_it_can_be_taken_back(own_profile: None) -> None:
    profile.learn_address("call me sir")
    assert profile.learn_address("stop calling me sir") == ""
    assert profile.address() == ""


def test_a_name_is_used_when_no_address_was_asked_for(own_profile: None) -> None:
    assert profile.learn_address("my name is Priya") == "Priya"
    profile.learn_address("call me boss")
    profile.learn_address("my name is Priya")
    assert profile.address() == "boss"
