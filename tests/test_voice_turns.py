"""Hands-free listening and what gets read aloud."""

import threading
import wave
from pathlib import Path

import numpy as np
import pytest

from void.voice.asr import TARGET_RATE, asr_available, resample_to_16k, wait_for_turn
from void.voice.mouth import MOUTH_FPS, mouth_track
from void.voice.tts import speak_to_wav, split_ready, spoken_parts


def test_only_sentences_are_spoken() -> None:
    text = "## News\n- **One** thing. See [the site](https://a.example/x).\n```py\nprint(1)\n```\nhttps://b.example\nEnd"
    assert spoken_parts(text) == ["News", "One thing.", "See the site.", "End"]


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


needs_asr = pytest.mark.skipif(not asr_available(), reason="faster-whisper/sounddevice not installed")


class Clip:
    """Plays `audio` to the listener half a second per look."""

    def __init__(self, audio: np.ndarray) -> None:
        self.audio, self.at = audio, 0

    def __call__(self) -> np.ndarray:
        self.at += TARGET_RATE // 2
        return self.audio[: self.at]


@needs_asr
def test_listening_ends_after_speech_and_a_pause(tmp_path: Path) -> None:
    speak_to_wav("Please make a shopping list.", tmp_path / "a.wav")
    with wave.open(str(tmp_path / "a.wav")) as wav:
        pcm = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        speech = resample_to_16k(pcm, wav.getframerate())
    clip = Clip(np.concatenate([speech, np.zeros(30 * TARGET_RATE, dtype=np.float32)]))
    assert wait_for_turn(clip, threading.Event(), poll_s=0) is True
    assert len(speech) * 0.7 < clip.at < len(speech) + 3 * TARGET_RATE


@needs_asr
def test_silence_and_cancel_end_without_speech() -> None:
    quiet = Clip(np.zeros(60 * TARGET_RATE, dtype=np.float32))
    assert wait_for_turn(quiet, threading.Event(), no_speech_s=5, poll_s=0) is False
    assert quiet.at == 5 * TARGET_RATE
    cancelled = threading.Event()
    cancelled.set()
    assert wait_for_turn(quiet, cancelled) is False
