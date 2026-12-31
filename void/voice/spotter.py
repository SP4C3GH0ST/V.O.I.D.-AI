"""Hears "stop" while V.O.I.D. is talking, by reading the last second and a half over and over.

On the GPU this borrows the main recognizer, which is idle while V.O.I.D. speaks: about 80 ms a look, and over
V.O.I.D.'s own echo it heard twice as many orders as the small CPU model. Without a GPU, a small model on its own
CPU thread does the job.

No hotwords: telling Whisper to expect "stop" made it hear "stop" in V.O.I.D.'s own echo (23 in 176 looks).
"""

from __future__ import annotations

import logging
import math
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np

from void.voice import asr

log = logging.getLogger("void.voice")

RATE = 16_000
MODEL = "tiny.en"
# Long enough for "hold on" / "VOID stop"; short enough to stay fast.
WINDOW_S = 1.6
Look = tuple[list[tuple[str, float, float]], float]
"""The words, and how certain it is of them, from 0 to 1."""
_lock = threading.Lock()
_model: Any = None
_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="void-spot")


def _load(root: Path) -> Any:
    global _model
    with _lock:
        if _model is None:
            from faster_whisper import WhisperModel

            _model = WhisperModel(
                MODEL,
                device="cpu",
                compute_type="int8",
                cpu_threads=4,
                download_root=str(root),
                local_files_only=True,
            )
    return _model


def available(root: Path) -> bool:
    return any(root.glob("models--Systran--faster-whisper-tiny.en"))


def warm_up(root: Path) -> Future[Any]:
    return _worker.submit(_load, root)


def _level(audio: np.ndarray) -> np.ndarray:
    x = np.asarray(audio, dtype=np.float32)
    peak = float(np.max(np.abs(x))) if len(x) else 0.0
    return x if peak < 1e-4 else np.asarray(x * (0.9 / peak), dtype=np.float32)


def _read(model: Any, audio: np.ndarray) -> Look:
    """Words heard, all timed at 0: an order drops the whole buffer, so where it began does not matter."""
    segments, _info = model.transcribe(
        _level(audio),
        beam_size=1,
        language="en",
        vad_filter=False,
        condition_on_previous_text=False,
        without_timestamps=True,
        temperature=0.0,
    )
    out: list[tuple[str, float, float]] = []
    certain = []
    for segment in segments:
        if segment.no_speech_prob > 0.8:
            continue
        out.extend((word, 0.0, 0.0) for word in segment.text.split())
        certain.append(math.exp(segment.avg_logprob))
    if not asr.sayable(len(out), len(audio) / asr.TARGET_RATE):
        return [], 0.0
    return out, sum(certain) / max(1, len(certain))


def _words(root: Path, audio: np.ndarray) -> Look:
    return _read(_load(root), audio)


def _main_on_gpu() -> Any:
    """The main recognizer when it is already loaded on the GPU, else None. Never loads anything."""
    model = asr._model
    if model is None or asr._spare_gpu:
        return None
    return model if getattr(model.model, "device", "cpu") == "cuda" else None


def _main_words(audio: np.ndarray) -> Look | None:
    model = _main_on_gpu()
    return None if model is None else _read(model, audio)


def on_gpu() -> bool:
    return _main_on_gpu() is not None


def listen(root: Path, audio: np.ndarray) -> Future[Look]:
    """Words in the last WINDOW_S of `audio`."""
    clip = np.asarray(audio[-int(WINDOW_S * RATE) :], dtype=np.float32)
    if on_gpu():
        # The main recognizer's own thread: a GPU model used from another thread crashes at exit.
        main: Future[Look | None] = asr._worker.submit(_main_words, clip)
        out: Future[Look] = Future()

        def answer(f: Future[Any]) -> None:
            if not out.set_running_or_notify_cancel():
                return  # the reply was cut meanwhile, nobody is waiting any more
            error = f.exception()
            if error is not None:
                out.set_exception(error)
            else:
                out.set_result(f.result())

        def done(f: Future[Look | None]) -> None:
            if f.exception() is None and f.result() is None:  # the GPU was handed over meanwhile
                _worker.submit(_words, root, clip).add_done_callback(answer)
            else:
                answer(f)

        main.add_done_callback(done)
        return out
    return _worker.submit(_words, root, clip)
