"""Hands-free listening and what gets read aloud."""

import threading
import wave
from pathlib import Path

import numpy as np
import pytest

from void.voice.asr import TARGET_RATE, asr_available, resample_to_16k, wait_for_turn
from void.voice.tts import speak_to_wav, spoken_parts


def test_only_sentences_are_spoken() -> None:
    text = "## News\n- **One** thing. See [the site](https://a.example/x).\n```py\nprint(1)\n```\nhttps://b.example\nEnd"
    assert spoken_parts(text) == ["News", "One thing.", "See the site.", "End"]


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
