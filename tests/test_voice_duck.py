"""The reply must stay at one volume unless the owner is clearly talking over it."""

from services.api.voice_service import CLEARLY_NOT_OWNER, OWNER_CUT_LOOKS, OWNER_CUT_MARGIN, SPEECH_GRACE_S


def should_duck(margin: float | None) -> bool:
    """Same rule as VoiceService._watch: only a clear owner match lowers the reply."""
    return margin is not None and margin > OWNER_CUT_MARGIN


def should_cut(owner_looks: int) -> bool:
    """Same rule as VoiceService._watch: several clear looks cut the reply without Whisper."""
    return owner_looks >= OWNER_CUT_LOOKS


def test_echo_and_unknown_voices_do_not_duck() -> None:
    assert not should_duck(None)
    assert not should_duck(-0.4)
    assert not should_duck(CLEARLY_NOT_OWNER)
    assert not should_duck(-0.01)
    assert not should_duck(0.0)
    assert not should_duck(OWNER_CUT_MARGIN)


def test_the_owner_does_duck() -> None:
    assert should_duck(OWNER_CUT_MARGIN + 0.01)
    assert should_duck(0.3)


def test_a_clear_allowed_voice_needs_several_looks_to_cut() -> None:
    assert not should_cut(0)
    assert not should_cut(OWNER_CUT_LOOKS - 1)
    assert should_cut(OWNER_CUT_LOOKS)
    assert OWNER_CUT_LOOKS >= 2
    assert SPEECH_GRACE_S >= 0.35
    assert SPEECH_GRACE_S <= 1.5
    assert OWNER_CUT_LOOKS >= 3
