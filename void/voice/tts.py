"""Local text-to-speech: Kokoro when installed, otherwise the Windows synthesizer (SAPI).

For SAPI the text travels in an environment variable, never inside the PowerShell command string, so spoken text
cannot become code. Children get a scrubbed environment: no VOID tokens ever reach a tool process.
"""

from __future__ import annotations

import importlib.util
import logging
import os
import queue
import re
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

log = logging.getLogger("void.voice")

_SPEAK_PS = (
    "Add-Type -AssemblyName System.Speech; "
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
    "$s.Speak($env:VOID_TTS_TEXT); $s.Dispose()"
)
_WAV_PS = (
    "Add-Type -AssemblyName System.Speech; "
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
    "$s.SetOutputToWaveFile($env:VOID_TTS_WAV); "
    "$s.Speak($env:VOID_TTS_TEXT); $s.Dispose()"
)
_KEEP_ENV = (
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "PROGRAMDATA",
    "ALLUSERSPROFILE",
    "WINDIR",
    "PATH",
    "PATHEXT",
    "TEMP",
    "TMP",
    "USERPROFILE",
    "LOCALAPPDATA",
    "APPDATA",
    "HOMEDRIVE",
    "HOMEPATH",
    "COMSPEC",
)


def _child_env(extra: dict[str, str]) -> dict[str, str]:
    env = {k: v for k in _KEEP_ENV if (v := os.environ.get(k)) is not None}
    env.update(extra)
    return env


def _powershell() -> str:
    return os.path.join(
        os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe"
    )


def speak_to_wav(text: str, wav_path: Path) -> None:
    """Synthesize `text` into a WAV file. Used by tests and diagnostics; plays nothing aloud."""
    result = subprocess.run(  # noqa: S603
        [_powershell(), "-NoProfile", "-Command", _WAV_PS],
        env=_child_env({"VOID_TTS_TEXT": text, "VOID_TTS_WAV": str(wav_path)}),
        capture_output=True,
        timeout=60,
        check=False,
    )
    if result.returncode != 0 or not wav_path.exists():
        raise RuntimeError("speech synthesizer failed to write the WAV file")


_KOKORO_FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")
_kokoro: Any = None
_kokoro_lock = threading.Lock()


def natural_voice_available(root: Path) -> bool:
    return importlib.util.find_spec("kokoro_onnx") is not None and all(
        (root / name).is_file() for name in _KOKORO_FILES
    )


def _load_kokoro(root: Path) -> Any:
    global _kokoro
    with _kokoro_lock:
        if _kokoro is None:
            from kokoro_onnx import Kokoro

            model, voices = (str(root / name) for name in _KOKORO_FILES)
            _kokoro = Kokoro(model, voices)
        return _kokoro


def synthesize(text: str, root: Path, voice: str) -> tuple[np.ndarray, int]:
    lang = "en-gb" if voice.startswith("b") else "en-us"
    samples, rate = _load_kokoro(root).create(text, voice=voice, speed=1.05, lang=lang)
    return np.asarray(samples, dtype=np.float32), int(rate)


def spoken_parts(text: str) -> list[str]:
    """Markdown reduced to sentences worth saying: no code, links, table bars or formatting marks."""
    text = re.sub(r"```.*?(```|$)", "\n", text, flags=re.DOTALL)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"^\s*(#+|[-*+>]|\|)\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"[*`|]|__|~~", " ", text)
    parts = re.split(r"\n+|(?<=[.!?])\s+", text)
    clean = (re.sub(r"\s+", " ", part).strip() for part in parts)
    return [part for part in clean if re.search(r"\w", part)]


class Speaker:
    """Speaks through the default output device, one utterance at a time; stop is immediate.

    Kokoro when its model files are present, otherwise the Windows voices.
    """

    def __init__(self, root: Path, voice: str, on_finish: Callable[[], None] | None = None) -> None:
        self._root = root
        self._voice = voice
        self._on_finish = on_finish
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def voice_name(self) -> str:
        return f"Kokoro {self._voice}" if natural_voice_available(self._root) else "Windows voice"

    @property
    def speaking(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and not self._stop.is_set()

    def start(self, text: str) -> None:
        self.stop()
        stop = self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(text, stop), daemon=True, name="void-tts")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is not None:
            thread.join(timeout=3)

    def _run(self, text: str, stop: threading.Event) -> None:
        parts = spoken_parts(text)
        try:
            if parts and natural_voice_available(self._root):
                try:
                    self._play(parts, stop)
                except Exception:
                    log.exception("natural voice failed; using the Windows voice")
                    self._sapi(" ".join(parts), stop)
            elif parts:
                self._sapi(" ".join(parts), stop)
        except Exception:
            log.exception("speech output failed")
        if not stop.is_set():
            stop.set()
            if self._on_finish is not None:
                self._on_finish()

    def _play(self, parts: list[str], stop: threading.Event) -> None:
        import sounddevice as sd

        # The next sentence is prepared while the current one plays, so there are no gaps.
        ready: queue.Queue[tuple[np.ndarray, int] | Exception | None] = queue.Queue()

        def produce() -> None:
            try:
                for part in parts:
                    if stop.is_set():
                        return
                    ready.put(synthesize(part, self._root, self._voice))
                ready.put(None)
            except Exception as e:
                ready.put(e)

        threading.Thread(target=produce, daemon=True, name="void-tts-synth").start()
        stream: Any = None
        try:
            while not stop.is_set():
                try:
                    item = ready.get(timeout=0.05)
                except queue.Empty:
                    continue
                if item is None:
                    break
                if isinstance(item, Exception):
                    raise item
                samples, rate = item
                if stream is None:
                    stream = sd.OutputStream(samplerate=rate, channels=1, dtype="float32")
                    stream.start()
                step = rate // 20
                for at in range(0, len(samples), step):
                    if stop.is_set():
                        break
                    stream.write(samples[at : at + step].reshape(-1, 1))
        finally:
            if stream is not None:
                if stop.is_set():
                    stream.abort()
                else:
                    stream.stop()
                stream.close()

    def _sapi(self, text: str, stop: threading.Event) -> None:
        proc = subprocess.Popen(  # noqa: S603
            [_powershell(), "-NoProfile", "-Command", _SPEAK_PS],
            env=_child_env({"VOID_TTS_TEXT": text}),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        while proc.poll() is None:
            if stop.wait(0.05):
                proc.kill()
                proc.wait(timeout=3)
