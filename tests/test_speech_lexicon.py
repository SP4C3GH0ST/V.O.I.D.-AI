"""Speech lexicon: parse corrections and apply learned rewrites."""

from void.voice.lexicon import apply, load, parse_correction


def test_parse_i_said_not() -> None:
    assert parse_correction("I said Formula 1 not formula one.") == ("formula one", "Formula 1")


def test_parse_you_heard() -> None:
    assert parse_correction("You heard microcomputing, I meant personal computing.") == (
        "microcomputing",
        "personal computing",
    )


def test_apply_learned_phrase() -> None:
    load([("microcomputing", "personal computing", 3)])
    assert "personal computing" in apply("Microcomputing.").casefold()


def test_ignore_non_correction() -> None:
    assert parse_correction("Open Word and write about computers.") is None
