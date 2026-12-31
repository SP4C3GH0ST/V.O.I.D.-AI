"""Hands-free listening and what gets read aloud."""

import threading
import wave
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

import services.api.voice_service as voice_service
from void.voice import asr, spotter
from void.voice.asr import (
    TARGET_RATE,
    asr_available,
    believable,
    goes_on,
    resample_to_16k,
    sayable,
    wait_for_turn,
)
from void.voice.barge import interruption, unfinished, without_echo
from void.voice.echo import BLOCK, RATE, EchoPath
from void.voice.mouth import MOUTH_FPS, mouth_track
from void.voice.tts import pause_after, speak_to_wav, split_ready, spoken_parts


def test_only_sentences_are_spoken() -> None:
    text = "## News\n- **One** thing. See [the site](https://a.example/x).\n```py\nprint(1)\n```\nhttps://b.example\nEnd"
    assert spoken_parts(text) == ["News", "One thing.", "See the site.", "End"]


def test_natural_pauses_follow_punctuation() -> None:
    assert pause_after("Ready?") > pause_after("Ready.")
    assert pause_after("Ready.") > pause_after("Ready,")
    assert pause_after("Ready,") > 0


def test_speech_starts_before_the_reply_is_finished() -> None:
    assert split_ready("The note is ready. It has", True) == ("The note is ready.", " It has")
    assert (
        split_ready("Well, I looked at your calendar, and it", True)[0] == "Well, I looked at your calendar,"
    )
    assert split_ready("Well, I looked at your calendar, and it", False)[0] == ""
    assert split_ready("Version 3.14 is", True)[0] == ""
    assert split_ready("See [the. site", True)[0] == ""
    assert split_ready("```py\nprint(1)\n", True)[0] == ""


def test_the_mouth_follows_the_sound() -> None:
    rate = 24_000
    t = np.arange(rate // 2) / rate

    def vowel(*formants: int) -> np.ndarray:
        # The second formant is always the weaker one.
        waves = (0.2 / (1 + 2 * i) * np.sin(2 * np.pi * f * t) for i, f in enumerate(formants))
        return np.asarray(sum(waves), dtype=np.float32)

    ah, oo, ee = vowel(750, 1200), vowel(320, 950), vowel(300, 2300)
    track = np.array(mouth_track(np.concatenate([ah, np.zeros(rate // 2, dtype=np.float32), oo, ee]), rate))
    assert len(track) == 2 * MOUTH_FPS
    a, quiet, o, e = (track[i * 20 + 5 : i * 20 + 15].mean(axis=0) for i in range(4))
    assert quiet[0] == 0 and a[0] > o[0] + 30 and a[0] > e[0] + 30
    assert e[1] > a[1] > o[1]
    assert mouth_track(np.zeros(0, dtype=np.float32), rate) == []


def test_lips_meet_for_m_and_touch_the_teeth_for_f() -> None:
    rate = 24_000
    t = np.arange(rate // 5) / rate
    vowel = np.asarray(
        0.2 * np.sin(2 * np.pi * 750 * t) + 0.1 * np.sin(2 * np.pi * 1200 * t), dtype=np.float32
    )
    quiet = np.zeros(rate // 10, dtype=np.float32)
    hiss = np.random.default_rng(0).normal(0, 0.1, rate // 10).astype(np.float32)
    hiss = np.diff(np.diff(hiss, prepend=0), prepend=0).astype(np.float32)  # high frequencies only
    track = np.array(mouth_track(np.concatenate([vowel, quiet, vowel, hiss, vowel]), rate, "abafa"))
    assert track[8:12, 2].max() == 100 and track[9:12, 0].max() < 60
    assert track[20:24, 3].max() == 100
    assert track[2:6, 2:].max() == 0 and track[14:18, 2:].max() == 0


def heard(text: str) -> list[tuple[str, float, float]]:
    return [(word, round(i * 0.3, 1), round(i * 0.3 + 0.3, 1)) for i, word in enumerate(text.split())]


def test_the_owner_is_told_apart_from_an_echo() -> None:
    said = "Saturn has one hundred and forty six known moons, sir. Titan is the largest."
    assert interruption(heard("has 146 known moves"), said) is None
    assert interruption(heard("Titan is the largest"), said) is None
    assert interruption([], said) is None
    assert interruption(heard("the largest. Stop!"), said) == (0.6, True)
    # A long mishearing that happens to contain "enough" is not an order to stop.
    long_enough = interruption(heard("I think it's enough to show up or something"), said)
    assert long_enough is None or long_enough[1] is False
    echoed = "I think it's enough to show up or something."
    assert interruption(heard(echoed), echoed) is None
    shut = interruption(heard("shut up now"), said)
    assert shut is not None and shut[1] is True
    assert interruption(heard("Stop"), "") == (0.0, True)
    assert interruption(heard("Titan is no what about Jupiter"), said) == (0.6, False)
    # Before any sound is played there is nothing to echo.
    assert interruption(heard("and also butter"), "") == (0.0, False)


def test_its_own_words_are_not_a_turn() -> None:
    # Real cases from 2026-12-24: each of these was sent as if the owner had said it.
    said = (
        "Movements are patterns of motion and in the detail that the eye misses. "
        "Leave a comment. Let me know if you'd like."
    )
    for echo in (
        "are patterns of motion.",
        "and in the detail that the...",
        "Leave a block check. Let me know if you'd like.",
    ):
        assert without_echo(echo, said) == ""
    assert (
        without_echo("Let me know if you'd like. Yes, tell me about Loki.", said)
        == "Yes, tell me about Loki."
    )
    for own in ("Thank you.", "What are patterns in Python?", "No, tell me the whole story"):
        assert without_echo(own, said) == own
    assert without_echo("continue", "Shall I continue?") == "continue"


def test_a_phrase_made_up_from_noise_is_dropped_but_a_real_one_is_kept() -> None:
    # Word probabilities measured with large-v3-turbo.
    assert not believable([("Thank", 0, 0.1, 0.03), ("you.", 0.1, 0.2, 1.0)])
    assert believable([("Thank", 0, 0.3, 0.85), ("you.", 0.3, 0.5, 0.91)])
    assert believable([("Okay,", 0, 0.3, 0.19), ("bye.", 0.3, 0.5, 0.86)])


def test_more_words_than_anybody_can_say_were_never_said(monkeypatch: pytest.MonkeyPatch) -> None:
    """ "Wait." 111 times out of 1.6 seconds of echo once ended a story."""

    class Stuck:
        said = 111

        def transcribe(self, _audio: Any, **_: Any) -> tuple[list[Any], None]:
            words = [SimpleNamespace(word=" Wait.", start=0.0, end=1.5, probability=0.9)] * self.said
            text = " Wait." * self.said
            return [SimpleNamespace(words=words, text=text, avg_logprob=-0.1, no_speech_prob=0.0)], None

    stuck, sound = Stuck(), np.zeros(int(1.6 * TARGET_RATE), np.float32)
    monkeypatch.setattr(asr, "_load_model", lambda *_: stuck)
    assert asr._transcribe(Path(), "", sound, beam_size=1) == ([], "")
    assert spotter._read(stuck, sound) == ([], 0.0)
    # Said by someone in a hurry it still counts.
    stuck.said = 6
    assert len(asr._transcribe(Path(), "", sound, beam_size=1)[0]) == 6 == len(spotter._read(stuck, sound)[0])
    assert sayable(40, 6.5) and not sayable(80, 6.5)


def test_someone_thinking_in_the_middle_of_a_sentence_is_waited_for() -> None:
    assert unfinished("Give me a summary of the") and unfinished("I want, um")
    assert not unfinished("Tell me about Loki.") and not unfinished("What are you thinking of?")


@pytest.mark.parametrize(
    "whole",
    ["Turn it on.", "Tell me what volcanoes are.", "Switch it off, please.", "Log in.", "Leave it open."],
)
def test_a_whole_sentence_is_answered_at_once(whole: str) -> None:
    """Each of these used to wait until thirty seconds had been recorded."""
    assert not unfinished(whole)
    assert unfinished(whole.replace(".", "...")) and unfinished(whole.replace(".", ","))


class Clip:
    """Plays `audio` to the listener half a second per look."""

    def __init__(self, audio: np.ndarray) -> None:
        self.audio, self.at = audio, 0

    def __call__(self) -> np.ndarray:
        self.at += TARGET_RATE // 2
        return self.audio[: self.at]


def test_a_pause_ends_the_turn_unless_they_go_on(monkeypatch: pytest.MonkeyPatch) -> None:
    def loud(window: np.ndarray) -> list[tuple[int, int]]:
        at = np.flatnonzero(np.abs(window) > 0.01)
        return [(int(at[0]), int(at[-1]) + 1)] if len(at) else []

    monkeypatch.setattr(asr, "_voices", loud)
    said = np.full(TARGET_RATE, 0.1, dtype=np.float32)
    quiet = np.zeros(3 * TARGET_RATE, dtype=np.float32)
    ended = Clip(np.concatenate([said, quiet]))
    assert not goes_on(ended, threading.Event(), TARGET_RATE, 1.0)
    more = Clip(np.concatenate([said, quiet[: TARGET_RATE // 2], said, quiet]))
    assert goes_on(more, threading.Event(), TARGET_RATE, 1.0)


def _speechlike(seconds: float, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    noise = np.convolve(rng.normal(0, 1, int(seconds * RATE)), np.ones(4) / 4, "same")
    syllables = np.repeat(rng.uniform(0, 1, int(seconds * 5) + 1), RATE // 5)[: len(noise)]
    return np.asarray(0.15 * noise * syllables, dtype=np.float32)


@pytest.mark.parametrize("late", [0.0, 0.25, 0.7])
def test_its_own_voice_is_removed_and_the_owner_is_kept(late: float) -> None:
    """0.7 s is more than a Bluetooth speaker adds, and more than the canceller can follow alone."""
    reply, owner = _speechlike(12, 1), _speechlike(2, 2)
    mic = np.zeros(15 * RATE, dtype=np.float32)
    start = int(late * RATE)
    mic[start : start + len(reply)] += 0.5 * reply
    mic[13 * RATE : 15 * RATE] += owner
    path = EchoPath()
    path.played(reply, RATE, 100.0)
    clean = np.concatenate(
        [path.clean(mic[i : i + BLOCK], 100 + (i + BLOCK) / RATE) for i in range(0, len(mic) - BLOCK, BLOCK)]
    )

    def level(x: np.ndarray, a: float, b: float) -> float:
        return float(np.sqrt(np.mean(x[int(a * RATE) : int(b * RATE)] ** 2)))

    assert level(clean, 6, 12) < 0.05 * level(mic, 6, 12)
    assert level(clean, 13.2, 14.9) > 0.3 * level(mic, 13.2, 14.9)


def test_it_knows_when_its_own_voice_has_left_the_room() -> None:
    late, reply = 0.35, _speechlike(6, 1)
    mic = np.zeros(9 * RATE, dtype=np.float32)
    mic[int(late * RATE) : int(late * RATE) + len(reply)] += 0.5 * reply
    path = EchoPath()
    path.played(reply, RATE, 100.0)
    path.played(np.zeros(RATE, dtype=np.float32), RATE, 106.0)  # the pause after a sentence is not a sound
    assert path.clear_for() is None  # nothing has been measured yet
    for i in range(0, len(mic) - BLOCK, BLOCK):
        path.clean(mic[i : i + BLOCK], 100 + (i + BLOCK) / RATE)
    clear = path.clear_for()
    assert clear is not None and abs(clear - (9 - 6 - late)) < 0.12


class _Settled:
    """Just enough of the voice service to ask what was said while the room was settling."""

    def __init__(self, clear: float | None, silent_for: float) -> None:
        self._echo = SimpleNamespace(clear_for=lambda: clear)
        self._speaker = SimpleNamespace(silent_for=silent_for)


@pytest.mark.parametrize(
    ("spans", "clear", "kept"),
    [
        ([(0.0, 0.4)], 1.1, 0.0),  # only the end of its own voice
        ([(0.0, 0.4), (0.7, 1.1)], 1.1, 0.85),  # and then a quick "yes"
        ([(0.7, 1.1)], None, 0.0),  # the same, in a room it has not measured: it could be a late echo
        ([(0.7, 1.45)], None, 0.85),  # still talking now, so it is a person in any room
        ([], 1.1, 0.0),
    ],
)
def test_a_quick_answer_is_kept_and_its_own_echo_is_not(
    monkeypatch: pytest.MonkeyPatch, spans: list[tuple[float, float]], clear: float | None, kept: float
) -> None:
    found = [(int(a * RATE), int(b * RATE)) for a, b in spans]
    monkeypatch.setattr(voice_service, "speech_spans", lambda _audio: found)
    audio = np.zeros(3 * RATE, dtype=np.float32)
    got = voice_service.VoiceService._answered_early(_Settled(clear, 1.45), audio)  # type: ignore[arg-type]
    assert abs(got / RATE - kept) < 0.02


needs_asr = pytest.mark.skipif(not asr_available(), reason="faster-whisper/sounddevice not installed")


@needs_asr
def test_listening_ends_after_speech_and_a_pause(tmp_path: Path) -> None:
    speak_to_wav("Please make a shopping list.", tmp_path / "a.wav")
    with wave.open(str(tmp_path / "a.wav")) as wav:
        pcm = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        speech = resample_to_16k(pcm, wav.getframerate())
    clip = Clip(np.concatenate([speech, np.zeros(30 * TARGET_RATE, dtype=np.float32)]))
    assert wait_for_turn(clip, threading.Event(), poll_s=0) is True
    from void.voice.asr import END_SILENCE_S

    # Ends after speech plus the configured end-silence (not mid-utterance, not after 30s).
    assert len(speech) * 0.7 < clip.at < len(speech) + int((END_SILENCE_S + 2.0) * TARGET_RATE)


@needs_asr
def test_silence_and_cancel_end_without_speech() -> None:
    quiet = Clip(np.zeros(60 * TARGET_RATE, dtype=np.float32))
    assert wait_for_turn(quiet, threading.Event(), no_speech_s=5, poll_s=0) is False
    assert quiet.at == 5 * TARGET_RATE
    cancelled = threading.Event()
    cancelled.set()
    assert wait_for_turn(quiet, cancelled) is False


@needs_asr
def test_barge_in_seed_hears_speech_already_in_the_buffer(tmp_path: Path) -> None:
    """After a cut-in, speech sits in the buffer with trailing silence — must commit, not hang."""
    speak_to_wav("Stop and look at the folder instead.", tmp_path / "cut.wav")
    with wave.open(str(tmp_path / "cut.wav")) as wav:
        pcm = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        speech = resample_to_16k(pcm, wav.getframerate())
    # Speech finished before listen resumed: only silence in the recent window.
    buf = np.concatenate([speech, np.zeros(int(2.5 * TARGET_RATE), dtype=np.float32)])
    clip = Clip(buf)
    assert wait_for_turn(clip, threading.Event(), seed_heard=True, end_silence_s=0.8, poll_s=0) is True
    assert clip.at < len(speech) + int(2.2 * TARGET_RATE)
