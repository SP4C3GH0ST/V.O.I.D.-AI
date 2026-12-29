from void.runtime.prompting import TITLE_CHARS, compose, current_style, repeat_note, title_from


def test_note_only_when_the_owner_repeats_themselves() -> None:
    assert repeat_note("Hi, how are you?", []) is None
    assert repeat_note("Hi, how are you?", ["tell me a story"]) is None
    note = repeat_note("hi how are you", ["Hi, how are you?", "x", "HI  HOW ARE YOU!"])
    assert note is not None and "2 time(s)" in note
    assert repeat_note("???", ["!!!"]) is None


def test_compose_keeps_the_owner_text_first() -> None:
    style = current_style()
    assert compose("hello", []) == (f"hello\n\n{style}", False)
    again, repeated = compose("hello", ["Hello!"])
    assert repeated
    assert again.startswith(f"hello\n\n{style}\n\n[") and "1 time(s)" in again


def test_titles() -> None:
    assert title_from("\n\n  Plan   my week \nwith details") == "Plan my week"
    assert title_from("## Heading") == "Heading"
    assert title_from("```") == "New chat"
    long = title_from("word " * 50)
    assert len(long) <= TITLE_CHARS and long.endswith("word\u2026")
    assert len(title_from("x" * 500)) <= TITLE_CHARS
