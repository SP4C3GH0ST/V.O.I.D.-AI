"""Long speech must not be cut off by a short pause, and a short question is answered without a wait."""

from void.voice.asr import MAX_RECORD_S, TARGET_RATE, needed_silence_s
from void.voice.barge import pause_needed, unfinished


def test_long_turns_wait_for_a_real_pause() -> None:
    assert MAX_RECORD_S >= 120
    needed = [needed_silence_s(s * TARGET_RATE) for s in (3, 10, 25, 50, 100)]
    assert needed == sorted(needed) and needed[0] <= 1.0 and needed[-1] >= 2.0


def test_a_question_is_answered_sooner_than_a_thought() -> None:
    question = pause_needed("What is the capital of France?", 2)
    statement = pause_needed("Tell me about Saturn.", 2)
    open_end = pause_needed("Tell me about Saturn", 2)
    thinking = pause_needed("Please research solar policy and", 3)
    assert question < statement < open_end < thinking
    # The four seconds of silence before every answer are gone.
    assert question < 1.0 and statement < 1.1 and thinking >= 2.0
    # Someone who dictates breathes longer.
    assert pause_needed("And that was the end of the first chapter.", 60) > statement + 0.5


def test_unfinished_research_requests_are_waited_for() -> None:
    assert unfinished("Please research solar policy and")
    assert unfinished("Create a project to write")
    assert not unfinished("What is the capital of France?")
