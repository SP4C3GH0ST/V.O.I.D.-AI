"""Local speech recognition with faster-whisper, on the GPU when it can be used. Audio is decoded here, never by PyAV.

The model is loaded lazily on first use and cached for the life of the process. Model files live outside
the repository (settings.asr_root, on the owner's models drive by default).
"""

from __future__ import annotations

import importlib.util
import logging
import os
import threading
import wave
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from void.voice.echo import BLOCK, EchoPath

log = logging.getLogger("void.voice")

if TYPE_CHECKING:
    from faster_whisper import WhisperModel

TARGET_RATE = 16_000
# Long requests (research, dictation) need more than a minute; 60s was cutting people off.
MAX_RECORD_S = 300
# Natural mid-sentence pauses in long paragraphs need a real gap.
# Long enough that a mid-sentence breath does not end the turn.
END_SILENCE_S = 3.8
NO_SPEECH_S = 30.0
_POLL_S = 0.04
# If sound is still in the last this many seconds, the turn is not over.
_STILL_TALKING_S = 0.95
_STILL_RMS = 0.0025
# Given noise, Whisper writes a stock phrase such as "Thank you." It hardly believes the first word itself (3%,
# against 85% for a real one, measured 2026-12-24), so a short text with such a word was never said.
_SHORT_WORDS = 4
_UNBELIEVED = 0.1
_BASE_PROMPT = (
    "Hey VOID. Clear conversational English for a desktop assistant named VOID. "
    "Hi. How are you? I like you. Thank you. Stop. Wait. Enough. Cancel. Hold on. "
    "Remember that. Search the news. Run the next step."
)


def _prompt() -> str:
    from void.voice.lexicon import prompt_addon

    extra = ""
    try:
        from void.personal.profile import speech_hints

        hints = speech_hints()
        if hints:
            extra = " " + " ".join(hints)
    except Exception:
        extra = ""
    return _BASE_PROMPT + extra + prompt_addon()


Heard = tuple[str, float, float, float]
"""Word, start and end in seconds, and how sure the recognizer is of it."""

_model: WhisperModel | None = None
_model_key: tuple[str, str, bool] | None = None
_spare_gpu = False
# Everything runs on this one thread: a GPU model loaded on one thread and used on another crashes at exit.
_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="void-asr")


def asr_available() -> bool:
    return (
        importlib.util.find_spec("faster_whisper") is not None
        and importlib.util.find_spec("sounddevice") is not None
    )


def _add_gpu_libraries() -> None:
    """CTranslate2 needs NVIDIA's cuBLAS 12, which Ollama installs for its own use."""
    folder = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "lib" / "ollama" / "cuda_v12"
    if (folder / "cublas64_12.dll").is_file():
        os.add_dll_directory(str(folder))
        # CTranslate2 loads the library by name later, which searches PATH.
        if str(folder) not in os.environ.get("PATH", ""):
            os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ.get('PATH', '')}"


def spare_gpu(on: bool) -> None:
    """Keep recognition off the GPU, starting with the next use."""
    global _spare_gpu
    _spare_gpu = on


def release_gpu() -> bool:
    """Drop the recognizer so a large chat model can sit fully in VRAM. The next use loads it again."""
    spare_gpu(True)
    held = _model is not None

    def drop() -> None:
        global _model, _model_key
        _model = None
        _model_key = None

    try:
        # The recognizer thread may still be finishing its own load. A short wait here
        # raised TimeoutError, and the chat run treated that as its own deadline.
        _worker.submit(drop).result(timeout=180)
    except TimeoutError:
        log.info("speech recognizer did not release the GPU in time")
    return held


def _load_model(root: Path, name: str) -> WhisperModel:
    global _model, _model_key
    key = (str(root), name, _spare_gpu)
    if _model is None or _model_key != key:
        _model = None  # frees the GPU before anything else is loaded
        from faster_whisper import WhisperModel

        def load(device: str, kind: str, local: bool) -> WhisperModel:
            model = WhisperModel(
                name, device=device, compute_type=kind, download_root=str(root), local_files_only=local
            )
            # Runs the model once: a missing GPU library only shows up here, not on loading.
            list(model.transcribe(np.zeros(TARGET_RATE, dtype=np.float32), beam_size=1)[0])
            return model

        try:
            if _spare_gpu:
                raise RuntimeError("the GPU is needed elsewhere")
            _add_gpu_libraries()
            _model = load("cuda", "int8_float16", True)
        except Exception as e:
            log.info("speech recognition on the CPU: %s", e)
            try:
                _model = load("cpu", "int8", True)  # no network once the model is on disk
            except Exception:
                _model = load("cpu", "int8", False)
        _model_key = key
    return _model


def resample_to_16k(samples: np.ndarray, sample_rate: int) -> np.ndarray:
    if sample_rate == TARGET_RATE:
        return samples.astype(np.float32, copy=False)
    if len(samples) == 0:
        return np.zeros(0, dtype=np.float32)
    target_len = round(len(samples) * TARGET_RATE / sample_rate)
    positions = np.linspace(0, len(samples), target_len, endpoint=False)
    return np.asarray(np.interp(positions, np.arange(len(samples)), samples), dtype=np.float32)


def _transcribe(root: Path, name: str, audio: np.ndarray, beam_size: int) -> tuple[list[Heard], str]:
    # Long dictation keeps sentence context; short clips stay independent so echo does not poison them.
    long = len(audio) >= 10 * TARGET_RATE
    segments, _info = _load_model(root, name).transcribe(
        audio,
        beam_size=beam_size,
        best_of=beam_size,
        temperature=(0.0, 0.2, 0.4) if long else (0.0, 0.2),
        vad_filter=True,
        vad_parameters={
            "min_silence_duration_ms": 240,
            "min_speech_duration_ms": 50,
            "speech_pad_ms": 720,
            "threshold": 0.2,
        },
        word_timestamps=True,
        language="en",
        initial_prompt=_prompt(),
        condition_on_previous_text=long,
        # Quiet / low / high pitch was dropped as "no speech" at higher thresholds.
        no_speech_threshold=0.12,
        compression_ratio_threshold=2.45,
        log_prob_threshold=-1.25,
    )
    kept = list(segments)
    words = [
        (w.word, float(w.start), float(w.end), float(w.probability)) for s in kept for w in s.words or []
    ]
    return words, "".join(s.text for s in kept).strip()


def believable(words: list[Heard]) -> bool:
    """False for a phrase the recognizer made up from noise."""
    return len(words) > _SHORT_WORDS or all(p >= _UNBELIEVED for *_, p in words)


def transcribe_samples(
    samples: np.ndarray,
    sample_rate: int,
    root: Path,
    name: str,
    *,
    profile: Any = None,
) -> str:
    if len(samples) == 0:
        return ""
    from void.voice.clean import prepare

    audio = prepare(resample_to_16k(np.asarray(samples, dtype=np.float32).reshape(-1), sample_rate), profile)
    if len(audio) < TARGET_RATE // 4:
        return ""

    def run() -> str:
        # Stronger beam for final turns — catch every word of a long dictation.
        words, text = _transcribe(root, name, audio, beam_size=12)
        return text if believable(words) else ""

    return _worker.submit(run).result()


def transcribe_words(
    audio: np.ndarray, root: Path, name: str, *, profile: Any = None
) -> list[tuple[str, float, float]]:
    """English words with their start and end in seconds, from 16 kHz audio."""
    from void.voice.clean import prepare

    cleaned = prepare(audio, profile)
    if len(cleaned) < TARGET_RATE // 5:
        return []

    def run() -> list[tuple[str, float, float]]:
        words, _text = _transcribe(root, name, cleaned, beam_size=8)
        return [(w, start, end) for w, start, end, _p in words] if believable(words) else []

    return _worker.submit(run).result()


def warm_up(root: Path, name: str) -> Future[Any]:
    """Load the model while the owner is still talking."""
    return _worker.submit(_load_model, root, name)


def voice_in(audio: np.ndarray) -> bool:
    """Whether someone is speaking. Sensitive to quiet / low-pitch talk over a loud reply."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    if len(audio) == 0:
        return False
    if float(np.sqrt(np.mean(np.asarray(audio, dtype=np.float32) ** 2))) >= _STILL_RMS:
        return True
    return bool(
        get_speech_timestamps(audio, VadOptions(min_speech_duration_ms=40, speech_pad_ms=0, threshold=0.22))
    )


def needed_silence_s(audio_len: int, base: float = END_SILENCE_S) -> float:
    """Longer utterances get a longer pause before the turn ends, so thinking time is not cut short."""
    secs = audio_len / TARGET_RATE
    if secs >= 90:
        return max(base, 4.6)
    if secs >= 45:
        return max(base, 4.2)
    if secs >= 20:
        return max(base, 4.0)
    if secs >= 8:
        return max(base, 3.8)
    return base


def _buffer_has_speech(audio: np.ndarray, *, lookback_s: float = 4.0) -> bool:
    """Whether the mic buffer already holds speech (e.g. a barge-in before listen resumed)."""
    if len(audio) < TARGET_RATE // 4:
        return False
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    window = audio[-int(lookback_s * TARGET_RATE) :]
    if (
        voice_in(window[-int(_STILL_TALKING_S * TARGET_RATE) :])
        if len(window) >= TARGET_RATE // 10
        else False
    ):
        return True
    if len(window) < TARGET_RATE // 2:
        return False
    options = VadOptions(
        min_speech_duration_ms=40, min_silence_duration_ms=160, speech_pad_ms=200, threshold=0.2
    )
    return bool(get_speech_timestamps(window, options))


def wait_for_turn(
    snapshot: Callable[[], np.ndarray],
    cancel: threading.Event,
    *,
    no_speech_s: float = NO_SPEECH_S,
    end_silence_s: float = END_SILENCE_S,
    poll_s: float = _POLL_S,
    seed_heard: bool = False,
) -> bool:
    """Wait until the owner has spoken and then paused. False when cancelled or nothing was said.

    Silence is counted in wall-clock (or audio growth when poll_s is 0 in tests). Relying only on VAD
    end-timestamps ended long turns early whenever Whisper's VAD briefly missed quiet speech.

    `seed_heard` is for barge-in: speech is already in the buffer, so do not wait for a fresh utterance —
    only for the owner to finish and pause.
    """
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    options = VadOptions(
        min_speech_duration_ms=40, min_silence_duration_ms=160, speech_pad_ms=200, threshold=0.2
    )
    # Seed from the existing buffer so a cut-in that already ended is not treated as "nothing said".
    opening = snapshot()
    heard = seed_heard or _buffer_has_speech(opening)
    silence_s = 0.0
    prev_len = len(opening)
    # Only the recent second decides "still talking". A long window would keep old speech
    # visible to VAD and never start the end-of-turn silence clock.
    recent_s = 1.2
    while not cancel.wait(poll_s):
        audio = snapshot()
        grew = max(0, len(audio) - prev_len) / TARGET_RATE
        prev_len = len(audio)
        step = poll_s if poll_s > 0 else max(grew, 0.04)
        recent = audio[-int(recent_s * TARGET_RATE) :]
        speech = get_speech_timestamps(recent, options) if len(recent) >= TARGET_RATE // 2 else []
        energy = float(np.sqrt(np.mean(recent.astype(np.float32) ** 2))) if len(recent) else 0.0
        tail = audio[-int(_STILL_TALKING_S * TARGET_RATE) :]
        still = voice_in(tail) if len(tail) >= TARGET_RATE // 10 else False
        active = bool(speech) or still or energy >= _STILL_RMS
        if active:
            heard = True
            silence_s = 0.0
        elif heard:
            silence_s += step
        need = needed_silence_s(len(audio), end_silence_s)
        if heard and silence_s >= need:
            return True
        if len(audio) >= (MAX_RECORD_S if heard else no_speech_s) * TARGET_RATE:
            return heard
    return False


def transcribe_wav(path: Path, root: Path, name: str) -> str:
    """Transcribe a 16-bit PCM WAV (the format the synthesizer and the recorder produce)."""
    with wave.open(str(path)) as wav:
        channels = wav.getnchannels()
        width = wav.getsampwidth()
        rate = wav.getframerate()
        frames = wav.readframes(wav.getnframes())
    if width != 2:
        raise ValueError("only 16-bit PCM WAV files can be transcribed")
    audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1)
    return transcribe_samples(audio, rate, root, name)


def device_name() -> str | None:
    try:
        import sounddevice as sd

        device = sd.query_devices(kind="input")
        name = device.get("name") if isinstance(device, dict) else None
        return str(name) if name else None
    except Exception:  # no microphone configured: reported as None, never faked
        return None


class Recorder:
    """Capture from the default input device, 16 kHz mono. `stop` returns at most MAX_RECORD_S.

    With an `echo` path, V.O.I.D.'s own voice is removed as the sound comes in.
    """

    def __init__(self, echo: EchoPath | None = None) -> None:
        self._echo = echo
        self._frames: list[np.ndarray] = []
        self._soft: list[np.ndarray] = []
        self._raw: list[np.ndarray] | None = None
        self._stream: Any = None
        self._lock = threading.Lock()

    @property
    def recording(self) -> bool:
        return self._stream is not None

    def start(self, *, keep_raw: bool = False) -> None:
        """`keep_raw` also keeps the sound as it came in, for learning how V.O.I.D. sounds in this room."""
        import sounddevice as sd

        if self._stream is not None:
            raise RuntimeError("already recording")
        with self._lock:
            self._frames = []
            self._soft = []
            self._raw = [] if keep_raw else None
        if self._echo is not None:
            self._echo.start()

        def callback(indata: np.ndarray, _frames: int, _time: Any, _status: Any) -> None:
            block = np.array(indata[:, 0], dtype=np.float32)
            if self._raw is not None:
                self._raw.append(block)
            soft = block
            if self._echo is not None:
                block, soft = self._echo.clean_both(block, self._echo.clock())
            with self._lock:
                self._frames.append(block)
                self._soft.append(soft)

        stream = sd.InputStream(
            samplerate=TARGET_RATE, channels=1, dtype="float32", blocksize=BLOCK, callback=callback
        )
        stream.start()
        self._stream = stream

    def snapshot(self) -> np.ndarray:
        """What has been captured so far, without stopping."""
        with self._lock:
            return np.concatenate(self._frames) if self._frames else np.zeros(0, dtype=np.float32)

    def soft_snapshot(self) -> np.ndarray:
        """The same moments with the echo removed but quiet leftovers kept (see EchoPath.clean_both)."""
        with self._lock:
            return np.concatenate(self._soft) if self._soft else np.zeros(0, dtype=np.float32)

    def use_soft(self) -> None:
        """From now on the recording holds the ungated sound, so a cut-in's first words are not lost."""
        with self._lock:
            if self._soft:
                self._frames = [np.concatenate(self._soft)]

    def raw(self) -> np.ndarray:
        """The same moments before echo removal, when they were kept."""
        kept, self._raw = self._raw, None
        return np.concatenate(kept) if kept else np.zeros(0, dtype=np.float32)

    def drop_before(self, sample: int) -> None:
        """Forget everything before `sample`, counted as in `snapshot`, and keep recording."""
        with self._lock:
            if self._frames:
                self._frames = [np.concatenate(self._frames)[sample:]]
            if self._soft:
                self._soft = [np.concatenate(self._soft)[sample:]]

    def stop(self) -> np.ndarray:
        stream, self._stream = self._stream, None
        if stream is not None:
            stream.stop()
            stream.close()
        with self._lock:
            frames = self._frames
            self._frames = []
            self._soft = []
        if not frames:
            return np.zeros(0, dtype=np.float32)
        audio = np.concatenate(frames)
        return audio[: MAX_RECORD_S * TARGET_RATE]
