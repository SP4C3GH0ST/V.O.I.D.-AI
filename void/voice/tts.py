"""Local text-to-speech: Kokoro when installed, otherwise the Windows synthesizer (SAPI).

For SAPI the text travels in an environment variable, never inside the PowerShell command string, so spoken text
cannot become code. Children get a scrubbed environment: no VOID tokens ever reach a tool process.
"""

from __future__ import annotations

import importlib.util
import logging
import math
import os
import queue
import re
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import numpy as np

from void.voice.echo import RATE as ECHO_RATE
from void.voice.echo import EchoPath, to_reference
from void.voice.mouth import mouth_track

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
    kokoro = _load_kokoro(root)
    style = np.mean([kokoro.get_voice_style(name) for name in voice.split("+")], axis=0)
    # Composed Jarvis pace: slightly unhurried so phrasing and pauses read clearly.
    samples, rate = kokoro.create(text, voice=style, speed=0.97, lang=lang)
    audio = _crisp(np.asarray(samples, dtype=np.float32), int(rate))
    return audio, int(rate)


def _crisp(samples: np.ndarray, rate: int) -> np.ndarray:
    """Strip soft lead-in, normalize, and keep the first phoneme sharp on real speakers."""
    audio: np.ndarray = np.asarray(samples, dtype=np.float32).reshape(-1)
    if len(audio) == 0:
        return audio
    peak = float(np.max(np.abs(audio)) or 1.0)
    thresh = max(0.008, 0.02 * peak)
    start = 0
    for i, sample in enumerate(audio):
        if abs(float(sample)) >= thresh:
            # Keep a few milliseconds before onset so consonants are not chopped.
            start = max(0, i - max(1, rate // 250))
            break
    audio = audio[start:]
    if len(audio) == 0:
        return audio
    # Mild presence: emphasize consonants without harshness.
    delayed = np.empty_like(audio)
    delayed[0] = audio[0]
    delayed[1:] = audio[:-1]
    sharpened: np.ndarray = audio + 0.18 * (audio - delayed)
    peak = float(np.max(np.abs(sharpened)) or 1.0)
    sharpened = sharpened * (0.92 / peak)
    # Tiny fade so the stream does not click; start already audible.
    fade = min(len(sharpened), max(1, rate // 400))
    sharpened[:fade] *= np.linspace(0.55, 1.0, fade, dtype=np.float32)
    return np.asarray(sharpened, dtype=np.float32)


def phonemes(text: str, root: Path, voice: str) -> str:
    """The sounds Kokoro makes for `text`, in IPA."""
    return str(_load_kokoro(root).tokenizer.phonemize(text, "en-gb" if voice.startswith("b") else "en-us"))


def spoken_parts(text: str) -> list[str]:
    """Markdown reduced to sentences worth saying: no code, links, table bars or formatting marks."""
    text = re.sub(r"```.*?(```|$)", "\n", text, flags=re.DOTALL)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"^\s*(#+|[-*+>]|\|)\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"[*`|]|__|~~", " ", text)
    # Never speak worker-log noise (click coords, screen sizes, bullet dumps of tool lines).
    text = re.sub(r"Clicked\s*\(\s*\d+\s*,\s*\d+\s*\)[^.!\n]*[.!]?", " ", text, flags=re.I)
    text = re.sub(r"\bScreen\s+\d+\s*[x\u00d7]\s*\d+\b", " ", text, flags=re.I)
    text = re.sub(
        r"^\s*[-*]\s+(Clicked|Screen|Looked at|Pressing|Opening)\b.*$", " ", text, flags=re.I | re.M
    )
    parts = re.split(r"\n+|(?<=[.!?])\s+", text)
    clean = (re.sub(r"\s+", " ", part).strip() for part in parts)
    return [part for part in clean if re.search(r"\w", part)]


def pause_after(part: str) -> float:
    """Natural breath after a spoken piece (seconds of silence before the next)."""
    t = part.rstrip()
    if not t:
        return 0.0
    if t.endswith(("?", "!")):
        return 0.38
    if t.endswith("."):
        return 0.3
    if t.endswith((":", ";")):
        return 0.22
    if t.endswith(","):
        return 0.14
    return 0.2


_SENTENCE_END = re.compile(r"[.!?:](?=\s)|\n")
_CLAUSE_END = re.compile(r"[,;](?=\s)")
FIRST_CLAUSE_CHARS = 8
# Every sentence is played this loud. The model speaks a short one up to 5 dB louder than a long one.
LEVEL_DB = -14.5
MAX_GAIN_DB = 6.0
PEAK = 0.97


def level(samples: np.ndarray) -> np.ndarray:
    """The same speech at one steady loudness. Only the gain of the whole sentence changes, never its sound."""
    voiced = samples[np.abs(samples) > 0.01]
    if len(voiced) < 200:
        return samples
    now = 20 * math.log10(float(np.sqrt(np.mean(np.square(voiced, dtype=np.float64)))))
    gain = 10 ** (max(-MAX_GAIN_DB, min(MAX_GAIN_DB, LEVEL_DB - now)) / 20)
    gain = min(gain, PEAK / max(float(np.max(np.abs(samples))), 1e-6))
    return np.asarray(samples * gain, dtype=np.float32)


def split_ready(buffer: str, first: bool) -> tuple[str, str]:
    """Text that can be spoken now, and what must wait for more. Nothing is cut inside a code block or link.

    The very first piece may end at a comma, so speech starts sooner.
    """
    ends = [m.end() for m in _SENTENCE_END.finditer(buffer)]
    if not ends and first:
        ends = [m.end() for m in _CLAUSE_END.finditer(buffer) if m.end() >= FIRST_CLAUSE_CHARS][:1]
    for end in reversed(ends):
        head = buffer[:end]
        if head.count("```") % 2 == 0 and head.rfind("[") <= head.rfind("]"):
            return head, buffer[end:]
    return "", buffer


class Speaker:
    """Speaks through the default output device, one utterance at a time; stop is immediate.

    An utterance can be fed while it is still being written: `begin`, `feed`..., `end`. Kokoro is used when its
    model files are present, otherwise the Windows voices.
    """

    def __init__(
        self,
        root: Path,
        voice: str,
        on_start: Callable[[], None] | None = None,
        on_finish: Callable[[], None] | None = None,
        on_mouth: Callable[[list[list[int]], float], None] | None = None,
        echo: EchoPath | None = None,
    ) -> None:
        self._echo = echo
        self._root = root
        self._voice = voice
        self._on_start = on_start
        self._on_finish = on_finish
        self._on_mouth = on_mouth
        self._loader: threading.Thread | None = None
        self._stop = threading.Event()
        self._audible = threading.Event()
        self._thread: threading.Thread | None = None
        self._text: queue.Queue[str | None] = queue.Queue()
        self._aloud: list[tuple[str, float]] = []
        self._silent_at = -math.inf
        self.utterance = 0
        """Counts up with each one."""
        self.finished = False
        """The last utterance was said to its end."""

    @property
    def silent_for(self) -> float:
        """Seconds since the last sound was handed to the speaker, which may still be playing it."""
        return 0.0 if self.speaking else time.monotonic() - self._silent_at

    @property
    def voice_name(self) -> str:
        return f"Kokoro {self._voice}" if natural_voice_available(self._root) else "Windows voice"

    @property
    def speaking(self) -> bool:
        """True only while sound is coming out."""
        return self._audible.is_set() and not self._stop.is_set()

    @property
    def busy(self) -> bool:
        """True from the start of an utterance to its end, also before the first sound."""
        return self._thread is not None and self._thread.is_alive()

    def aloud(self, within_s: float = 4.0) -> str:
        """What is being said, or was until `within_s` seconds ago (for live barge matching)."""
        since = time.monotonic() - within_s
        return " ".join(text for text, until in list(self._aloud) if until > since)

    def utterance_text(self) -> str:
        """The whole utterance so far — used to strip post-speech room echo from the next turn."""
        return " ".join(text for text, _ in list(self._aloud))

    def warm_up(self) -> None:
        if natural_voice_available(self._root):
            if self._loader is None:
                args = ("Ready.", self._root, self._voice)  # the first use is far slower than the rest
                self._loader = threading.Thread(
                    target=synthesize, args=args, daemon=True, name="void-tts-load"
                )
                self._loader.start()

    def start(self, text: str) -> None:
        self.begin()
        self.feed(text)
        self.end()

    def begin(self) -> None:
        self.stop()
        self._stop, self._audible, self._text = threading.Event(), threading.Event(), queue.Queue()
        self._aloud = []
        self.utterance += 1
        self.finished = False
        args = (self._text, self._stop, self._audible)
        self._thread = threading.Thread(target=self._run, args=args, daemon=True, name="void-tts")
        self._thread.start()

    def feed(self, text: str) -> None:
        self._text.put(text)

    def end(self) -> None:
        self._text.put(None)

    def stop(self) -> None:
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is not None:
            thread.join(timeout=3)

    def _run(self, text: queue.Queue[str | None], stop: threading.Event, audible: threading.Event) -> None:
        def started() -> None:
            if not audible.is_set() and not stop.is_set():
                audible.set()
                if self._on_start is not None:
                    self._on_start()

        given: list[str] = []
        parts = _incoming(text, stop, given)
        try:
            natural = natural_voice_available(self._root)
            if natural:
                try:
                    self._play(parts, stop, started)
                except Exception:
                    log.exception("natural voice failed; using the Windows voice")
                    natural = False
            if not natural:
                given.extend(_incoming(text, stop, []))
                if given and not stop.is_set():
                    started()
                    self._aloud.append((" ".join(given), math.inf))
                    self._sapi(" ".join(given), stop)
        except Exception:
            log.exception("speech output failed")
        if not stop.is_set():
            self.finished = True
            stop.set()
            if self._on_finish is not None:
                self._on_finish()

    def _write_audio(
        self,
        stream: Any,
        samples: np.ndarray,
        rate: int,
        stop: threading.Event,
        *,
        due: list[float],
    ) -> None:
        """Play samples and keep the echo canceller locked to what the room hears."""
        step = rate // 20
        reference = to_reference(samples, rate) if self._echo is not None else None
        for at in range(0, len(samples), step):
            if stop.is_set():
                break
            piece = samples[at : at + step]
            if self._echo is not None and reference is not None:
                now = self._echo.clock()
                due[0] = due[0] if due[0] > now else now + float(stream.latency)
                first, last = (n * ECHO_RATE // rate for n in (at, at + len(piece)))
                self._echo.played(reference[first:last], ECHO_RATE, due[0])
                due[0] += len(piece) / rate
            elif self._echo is not None:
                now = self._echo.clock()
                due[0] = due[0] if due[0] > now else now + float(stream.latency)
                self._echo.played(np.zeros(len(piece), dtype=np.float32), rate, due[0])
                due[0] += len(piece) / rate
            stream.write(piece.reshape(-1, 1))

    def _play(self, parts: Iterator[str], stop: threading.Event, started: Callable[[], None]) -> None:
        import sounddevice as sd

        # Next sentence synthesizes while the current one plays; natural pauses sit between pieces.
        ready: queue.Queue[tuple[np.ndarray, int, str] | Exception | None] = queue.Queue()

        def produce() -> None:
            try:
                for part in parts:
                    samples, rate = synthesize(part, self._root, self._voice)
                    ready.put((level(samples), rate, part))
                ready.put(None)
            except Exception as e:
                ready.put(e)

        threading.Thread(target=produce, daemon=True, name="void-tts-synth").start()
        stream: Any = None
        due = [0.0]
        try:
            while not stop.is_set():
                try:
                    item = ready.get(timeout=0.02)
                except queue.Empty:
                    continue
                if item is None:
                    break
                if isinstance(item, Exception):
                    raise item
                samples, rate, part = item
                if stream is None:
                    stream = sd.OutputStream(samplerate=rate, channels=1, dtype="float32", latency="low")
                    stream.start()
                    # Quiet lead-in so Bluetooth / device buffers do not eat the first word (~250 ms).
                    pad = np.zeros(max(1, rate // 4), dtype=np.float32)
                    self._write_audio(stream, pad, rate, stop, due=due)
                    started()
                hold = pause_after(part)
                self._aloud.append(
                    (part, time.monotonic() + len(samples) / rate + hold + float(stream.latency))
                )
                if self._on_mouth is not None:
                    at_time = time.time() + float(stream.latency)
                    sounds = phonemes(part, self._root, self._voice)
                    self._on_mouth(mouth_track(samples, rate, sounds), at_time)
                self._write_audio(stream, samples, rate, stop, due=due)
                if hold > 0 and not stop.is_set():
                    silence = np.zeros(max(1, int(rate * hold)), dtype=np.float32)
                    self._write_audio(stream, silence, rate, stop, due=due)
        finally:
            if stream is not None:
                if stop.is_set():
                    stream.abort()
                    if self._echo is not None:
                        self._echo.cut(self._echo.clock())
                else:
                    stream.stop()
                stream.close()
            self._silent_at = time.monotonic()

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


def _incoming(text: queue.Queue[str | None], stop: threading.Event, given: list[str]) -> Iterator[str]:
    """Speakable sentences as soon as each is complete. Everything yielded is also kept in `given`."""
    buffer, first = "", True
    while not stop.is_set():
        try:
            piece = text.get(timeout=0.05)
        except queue.Empty:
            continue
        if piece is None:
            text.put(None)  # leave the end marker for a fallback reader
        head, buffer = (buffer, "") if piece is None else split_ready(buffer + piece, first)
        for part in spoken_parts(head):
            first = False
            given.append(part)
            yield part
        if piece is None:
            return
