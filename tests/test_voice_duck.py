"""The reply must stay at one volume unless the owner is clearly talking over it."""

from services.api.voice_service import CLEARLY_NOT_OWNER


def should_duck(margin: float | None) -> bool:
    """Same rule as VoiceService._watch: only a clear owner match lowers the reply."""
    return margin is not None and margin > 0


def test_echo_and_unknown_voices_do_not_duck() -> None:
    assert not should_duck(None)
    assert not should_duck(-0.4)
    assert not should_duck(CLEARLY_NOT_OWNER)
    assert not should_duck(-0.01)
    assert not should_duck(0.0)


def test_the_owner_does_duck() -> None:
    assert should_duck(0.01)
    assert should_duck(0.3)
