"""The reply keeps one volume from its first word to its last, and only a clear owner match cuts it."""

from __future__ import annotations

import ast
import inspect

import numpy as np
import pytest

from services.api import voice_service
from services.api.voice_service import SPEECH_GRACE_S
from void.voice import tts
from void.voice.barge import TalkingOver, answer_to


def _db(samples: np.ndarray) -> float:
    voiced = samples[np.abs(samples) > 0.01]
    return float(20 * np.log10(np.sqrt(np.mean(voiced**2))))


@pytest.mark.parametrize("spoken_at", [0.05, 0.12, 0.3])
def test_quiet_and_loud_sentences_are_played_equally_loud(spoken_at: float) -> None:
    rng = np.random.default_rng(1)
    sentence = (rng.standard_normal(24_000) * spoken_at).astype(np.float32)
    played = tts.level(sentence)
    assert _db(played) == pytest.approx(tts.LEVEL_DB, abs=0.6 if spoken_at > 0.06 else 6.5)
    assert np.max(np.abs(played)) <= tts.PEAK + 1e-3
    assert played.dtype == np.float32


def test_silence_is_left_alone() -> None:
    quiet = np.zeros(4_000, dtype=np.float32)
    assert tts.level(quiet) is quiet


def test_nothing_lowers_the_voice_while_it_talks() -> None:
    """Lowering it on a hunch made the voice go up and down (docs/PROGRESS.md, H14)."""
    assert not hasattr(tts.Speaker, "duck")
    called = {
        n.attr for n in ast.walk(ast.parse(inspect.getsource(voice_service))) if isinstance(n, ast.Attribute)
    }
    assert "duck" not in called


def _looks_until_cut(
    margins: list[float | None], own: bool | None = False, every: float = 0.12
) -> int | None:
    over = TalkingOver()
    return next((n for n, m in enumerate(margins, 1) if over.look(m, own, every)), None)


def test_a_clear_allowed_voice_needs_more_than_one_look_to_cut() -> None:
    assert _looks_until_cut([0.9] * 10) == 2
    assert _looks_until_cut([0.9, -0.5] * 20) is None
    assert 0.35 <= SPEECH_GRACE_S <= 1.5


def test_a_voice_under_a_loud_reply_adds_up() -> None:
    """Middling looks with a dip between them: the old rule wanted three strong ones in a row."""
    assert _looks_until_cut([0.17, 0.2, 0.14, 0.21, None, 0.19, 0.2, 0.18]) == 7


def test_the_first_words_said_over_a_reply_are_not_forgotten() -> None:
    over = TalkingOver()
    looks = [-0.4, 0.17, 0.17, None, 0.17, 0.2, 0.25, 0.25, 0.25]
    assert [over.look(m, False, 0.12) for m in looks][-1]
    assert over.noticed_s == pytest.approx(7 * 0.12)
    over.look(-0.4, True, 0.12)
    assert over.noticed_s == 0.0


def test_its_own_voice_never_adds_up() -> None:
    assert _looks_until_cut([0.1] * 200) is None  # the most it ever looked like the owner in the measurements
    assert _looks_until_cut([0.9] * 50, own=True) is None


def test_looks_count_for_the_time_they_cover() -> None:
    often = _looks_until_cut([0.2] * 200, every=0.04)
    seldom = _looks_until_cut([0.2] * 200, every=0.12)
    assert often is not None and seldom is not None and abs(often * 0.04 - seldom * 0.12) < 0.05
    # After a pause in looking, one look still does not cut on its own.
    assert _looks_until_cut([0.9], every=30.0) is None


QUESTION = "Online research, or offline from what I already know, sir?"
CONFIRM = "Activate and run, only activate, change something, or cancel. What will it be, sir?"


@pytest.mark.parametrize(
    ("heard", "said", "kept"),
    [
        ("offline", QUESTION, "offline"),
        ("Online research.", QUESTION, "Online research."),
        ("only activate", CONFIRM, "only activate"),
        ("activate and run", CONFIRM, "activate and run"),
        ("what will it be sir activate and run", CONFIRM, "activate and run"),
        ("Already know, sir. Offline please.", QUESTION, "Offline please."),
        ("What will it be, sir?", CONFIRM, ""),
        ("monday and thursday at nine", "Tell me the days and a time, sir?", "monday and thursday at nine"),
    ],
)
def test_an_answer_that_repeats_the_question_is_not_an_echo(heard: str, said: str, kept: str) -> None:
    assert answer_to(heard, said) == kept
