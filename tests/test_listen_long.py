"""Long speech must not be cut off by a short pause."""

from void.voice.asr import END_SILENCE_S, MAX_RECORD_S, TARGET_RATE, needed_silence_s


def test_long_turns_wait_for_a_real_pause() -> None:
    assert MAX_RECORD_S >= 120
    assert END_SILENCE_S >= 1.2
    assert needed_silence_s(3 * TARGET_RATE) == END_SILENCE_S
    assert needed_silence_s(10 * TARGET_RATE) >= 1.5
    assert needed_silence_s(25 * TARGET_RATE) >= 1.8
    assert needed_silence_s(50 * TARGET_RATE) >= 2.0


def test_unfinished_research_requests_are_waited_for() -> None:
    from void.voice.barge import unfinished

    assert unfinished("Please research solar policy and")
    assert unfinished("Create a project to write")
    assert not unfinished("What is the capital of France?")
