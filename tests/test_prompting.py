import pytest

from void.runtime.prompting import (
    CONVERSE,
    TITLE_CHARS,
    compose,
    converses,
    current_style,
    repeat_note,
    title_from,
)


def test_note_only_when_the_owner_repeats_themselves() -> None:
    assert repeat_note("Hi, how are you?", []) is None
    assert repeat_note("Hi, how are you?", ["tell me a story"]) is None
    note = repeat_note("hi how are you", ["Hi, how are you?", "x", "HI  HOW ARE YOU!"])
    assert note is not None and "2 time(s)" in note
    assert repeat_note("???", ["!!!"]) is None


def test_compose_keeps_the_owner_text_first() -> None:
    style = current_style()
    assert compose("open chrome", []) == (f"open chrome\n\n{style}", False)
    assert compose("hello", []) == (f"hello\n\n{style}\n\n{CONVERSE}", False)
    again, repeated = compose("open chrome", ["Open Chrome!"])
    assert repeated
    assert again.startswith(f"open chrome\n\n{style}\n\n[") and "1 time(s)" in again


@pytest.mark.parametrize(
    ("text", "talk"),
    [
        ("I finally started learning the piano this week.", True),
        ("do you think I should buy an electric car?", True),
        ("why is the sky blue?", True),
        ("so what do you make of that?", True),
        ("open spotify and play something", False),
        ("can you please search adobe in the microsoft store", False),
        ("hey void, turn the volume down", False),
        ("write me a poem", False),
        ("thanks, that's useful", False),
        ("ok great", False),
        ("no", False),
        ("x" * 900, False),
        ("  ", False),
    ],
)
def test_only_talk_is_answered_with_talk(text: str, talk: bool) -> None:
    assert converses(text) is talk


def test_titles() -> None:
    assert title_from("\n\n  Plan   my week \nwith details") == "Plan my week"
    assert title_from("## Heading") == "Heading"
    assert title_from("```") == "New chat"
    long = title_from("word " * 50)
    assert len(long) <= TITLE_CHARS and long.endswith("word\u2026")
    assert len(title_from("x" * 500)) <= TITLE_CHARS
