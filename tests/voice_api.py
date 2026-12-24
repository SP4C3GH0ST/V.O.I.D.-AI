"""The real API with recorded speech in place of the microphone, for the desktop voice test only.

The phrases in VOID_TEST_SPEECH (separated by "|") are heard in real time, one per turn, with silence between.
A phrase that starts with "!" is said over the reply instead.
Speech recognition, the model, tools and spoken replies are all real.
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
    (phrase.startswith("!"), resample_to_16k(*synthesize(phrase.lstrip("!"), _settings.tts_root, "bf_emma")))
    for phrase in os.environ["VOID_TEST_SPEECH"].split("|")
]
_TALK_OVER_AFTER_S = 1.0


class RecordedSpeech:
    """An open microphone. A phrase is said when V.O.I.D. starts listening, or, with "!", over its reply."""

    service: Any = None

    def __init__(self) -> None:
        self.recording = False
        self._audio = np.zeros(0, dtype=np.float32)
        self._clip = np.zeros(0, dtype=np.float32)
        self._last = 0.0
        self._state = ""
        self._since = 0.0

    def start(self) -> None:
        self.__init__()  # type: ignore[misc]
        self.recording, self._last = True, time.monotonic()

    def _cue(self, now: float) -> None:
        state = self.service.state
        if state != self._state:
            self._state, self._since = state, now
            if state == "listening" and not len(self._clip) and _phrases and not _phrases[0][0]:
                self._clip = _phrases.pop(0)[1]
        if state == "speaking" and now - self._since > _TALK_OVER_AFTER_S and _phrases and _phrases[0][0]:
            self._clip = _phrases.pop(0)[1]

    def snapshot(self) -> np.ndarray:
        if self.recording:
            now = time.monotonic()
            self._cue(now)
            count = int((now - self._last) * TARGET_RATE)
            self._last += count / TARGET_RATE
            new = np.zeros(count, dtype=np.float32)
            said, self._clip = self._clip[:count], self._clip[count:]
            new[: len(said)] = said
            self._audio = np.concatenate([self._audio, new])
        return self._audio

    def drop_before(self, sample: int) -> None:
        self._audio = self._audio[sample:]

    def stop(self) -> np.ndarray:
        audio = self.snapshot()
        self.recording, self._audio = False, np.zeros(0, dtype=np.float32)
        return audio


if __name__ == "__main__":
    import services.api.voice_service as voice_service

    class Service(voice_service.VoiceService):
        def __init__(self, *args: Any) -> None:
            super().__init__(*args)
            RecordedSpeech.service = self

    voice_service.Recorder = RecordedSpeech  # type: ignore[attr-defined,assignment]
    voice_service.VoiceService = Service  # type: ignore[misc,assignment]
    runpy.run_module("services.api", run_name="__main__")
