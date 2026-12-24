"""The real API with recorded speech in place of the microphone, for the desktop voice test only.

Each time listening starts, the next phrase in VOID_TEST_SPEECH (separated by "|") is heard in real time,
followed by silence. Speech recognition, the model, tools and spoken replies are all real.
"""

from __future__ import annotations

import os
import runpy
import time
from typing import Any

import numpy as np

from void.settings import get_settings
from void.voice.asr import TARGET_RATE, resample_to_16k
from void.voice.tts import synthesize

_settings = get_settings()
_phrases = [
    resample_to_16k(*synthesize(phrase, _settings.tts_root, "bf_emma"))
    for phrase in os.environ["VOID_TEST_SPEECH"].split("|")
]


class RecordedSpeech:
    def __init__(self) -> None:
        self._started = 0.0
        self._audio: Any = None

    @property
    def recording(self) -> bool:
        return self._audio is not None

    def start(self) -> None:
        speech = _phrases.pop(0) if _phrases else np.zeros(0, dtype=np.float32)
        self._audio = np.concatenate([speech, np.zeros(60 * TARGET_RATE, dtype=np.float32)])
        self._started = time.monotonic()

    def snapshot(self) -> np.ndarray:
        if self._audio is None:
            return np.zeros(0, dtype=np.float32)
        heard: np.ndarray = self._audio[: int((time.monotonic() - self._started) * TARGET_RATE)]
        return heard

    def stop(self) -> np.ndarray:
        audio = self.snapshot()
        self._audio = None
        return audio


if __name__ == "__main__":
    import services.api.voice_service as voice_service

    voice_service.Recorder = RecordedSpeech  # type: ignore[attr-defined,assignment]
    runpy.run_module("services.api", run_name="__main__")
