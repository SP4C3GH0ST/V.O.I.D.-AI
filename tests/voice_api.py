"""The real API with recorded speech in place of the microphone, for the desktop voice test only.

The phrases in VOID_TEST_SPEECH (separated by "|") are heard in real time, one per turn, with silence between.
A phrase that starts with "!" is said over the reply instead.
The microphone also hears V.O.I.D.'s own voice as a room with a Bluetooth speaker returns it: late, reverberant,
distorted, and as loud as the owner. Speech recognition, the model, tools and spoken replies are all real.
With VOID_TEST_KNOWS_OWNER the voice setup has been done in this room; without it, as on a first start, it has not.
With VOID_TEST_QUIET nothing is heard in the real room: a speaker without sound takes as long as a real one.
"""

from __future__ import annotations

import os
import runpy
import threading
import time
from typing import Any

import numpy as np

import services.api.voice_service as voice_service
from void.settings import get_settings
from void.voice.asr import TARGET_RATE, resample_to_16k
from void.voice.echo import BLOCK, LEAD_S, EchoPath
from void.voice.tts import synthesize
from void.voice.voiceprint import MODEL_FILE, learn

_settings = get_settings()
_phrases = [
    (phrase.startswith("!"), resample_to_16k(*synthesize(phrase.lstrip("!"), _settings.tts_root, "bf_emma")))
    for phrase in os.environ["VOID_TEST_SPEECH"].split("|")
]
_TALK_OVER_AFTER_S = 4.0
_ECHO_LATE_S = 0.35
_ANSWER_AFTER_S = 0.15
_ECHO_TAPS = ((0.0, 1.0), (0.013, 0.4), (0.029, -0.3), (0.047, 0.2), (0.083, 0.1))
# A small speaker beside the microphone, as loud as the owner and distorted. Louder and worse ones are measured in
# docs/PROGRESS.md (H17): there, some of what is said over a reply goes unnoticed.
_DRIVE = 1.5
_LOUDNESS = 0.3


def _through_the_room(voice: np.ndarray) -> np.ndarray:
    parts = [g * np.roll(voice, int(d * TARGET_RATE)) for d, g in _ECHO_TAPS]
    return np.asarray(_LOUDNESS * np.tanh(_DRIVE * np.sum(parts, axis=0)), dtype=np.float32)


def _set_up_voices(service: Any) -> None:
    read = "Good evening. Most days I ask about films and the news. No, wait, that is not what I meant. "
    read += "Open the last file, tell me the time, and remind me what we decided yesterday. When I say stop, I stop."
    owner = resample_to_16k(*synthesize(read + " " + read, _settings.tts_root, "bf_emma"))
    own = resample_to_16k(*synthesize(voice_service.SAMPLE, _settings.tts_root, _settings.tts_voice))
    service._profile = learn(0.6 * owner, [_through_the_room(own)], _settings.speaker_root / MODEL_FILE)


class RecordedSpeech:
    """An open microphone. A phrase is said when V.O.I.D. starts listening, or, with "!", over its reply."""

    service: Any = None

    def __init__(self, echo: EchoPath | None = None) -> None:
        self._echo = echo
        self.recording = False
        self._lock = threading.Lock()
        self._audio = np.zeros(0, dtype=np.float32)
        self._soft = np.zeros(0, dtype=np.float32)
        self._clip = np.zeros(0, dtype=np.float32)
        self._noise = np.random.default_rng(0)
        self._state = ""
        self._since = 0.0
        self._answered = self._cut_in = False

    def start(self, **_kw: Any) -> None:
        self._audio = self._soft = self._clip = np.zeros(0, dtype=np.float32)
        self._state = ""
        if self._echo is not None:
            self._echo.start()
        self.recording = True
        threading.Thread(target=self._capture, daemon=True).start()

    def _capture(self) -> None:
        at = time.perf_counter()
        while self.recording:
            at += BLOCK / TARGET_RATE
            time.sleep(max(0.0, at - time.perf_counter()))
            self._cue(time.monotonic())
            block = self._noise.normal(0, 0.001, BLOCK).astype(np.float32)
            said, self._clip = self._clip[:BLOCK], self._clip[BLOCK:]
            block[: len(said)] += 0.6 * said
            soft = block
            if self._echo is not None:
                first = int((at - LEAD_S - _ECHO_LATE_S) * TARGET_RATE) - BLOCK
                with self._echo._lock:
                    parts = [g * self._echo._far(first - int(d * TARGET_RATE), BLOCK) for d, g in _ECHO_TAPS]
                block += (_LOUDNESS * np.tanh(_DRIVE * np.sum(parts, axis=0))).astype(np.float32)
                block, soft = self._echo.clean_both(block, at)
            with self._lock:
                self._audio = np.concatenate([self._audio, block])
                self._soft = np.concatenate([self._soft, soft])

    def _cue(self, now: float) -> None:
        state = self.service.state
        if state != self._state:
            # Someone who talked over the reply waits for the answer to that.
            self._state, self._since = state, now
            self._answered = state == "listening" and self._cut_in
            self._cut_in = self._cut_in and state != "listening"
        # People answer once they have heard the end, which comes out of the speaker late.
        ready = state == "listening" and now - self._since > _ECHO_LATE_S + _ANSWER_AFTER_S
        if ready and not self._answered and _phrases and not _phrases[0][0]:
            self._answered = True
            self._clip = _phrases.pop(0)[1]
        if state == "speaking" and now - self._since > _TALK_OVER_AFTER_S and _phrases and _phrases[0][0]:
            self._cut_in = True
            self._clip = _phrases.pop(0)[1]

    def snapshot(self) -> np.ndarray:
        with self._lock:
            return self._audio

    def soft_snapshot(self) -> np.ndarray:
        with self._lock:
            return self._soft

    def use_soft(self) -> None:
        with self._lock:
            self._audio = self._soft

    def drop_before(self, sample: int) -> None:
        with self._lock:
            self._audio, self._soft = self._audio[sample:], self._soft[sample:]

    def stop(self) -> np.ndarray:
        self.recording = False
        with self._lock:
            audio = self._audio
            self._audio = self._soft = np.zeros(0, dtype=np.float32)
        return audio


class SilentSpeaker:
    """Stands in for sounddevice's output stream."""

    latency = 0.05

    def __init__(self, samplerate: int, **_: Any) -> None:
        self._rate = samplerate

    def write(self, samples: np.ndarray) -> None:
        time.sleep(len(samples) / self._rate)

    def start(self) -> None: ...
    def stop(self) -> None: ...
    def abort(self) -> None: ...
    def close(self) -> None: ...


if __name__ == "__main__":
    if os.environ.get("VOID_TEST_QUIET"):
        import sounddevice

        sounddevice.OutputStream = SilentSpeaker

    class Service(voice_service.VoiceService):
        def __init__(self, *args: Any) -> None:
            super().__init__(*args)
            RecordedSpeech.service = self
            if os.environ.get("VOID_TEST_KNOWS_OWNER"):
                _set_up_voices(self)

        async def _transcribe(self, audio: Any, **kw: Any) -> str:
            text = await super()._transcribe(audio, **kw)
            print(f"heard {len(audio) / TARGET_RATE:.1f} s: {text!r}", flush=True)
            return text

    voice_service.Recorder = RecordedSpeech  # type: ignore[attr-defined,assignment]
    voice_service.VoiceService = Service  # type: ignore[misc,assignment]
    runpy.run_module("services.api", run_name="__main__")
