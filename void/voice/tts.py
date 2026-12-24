"""Local text-to-speech through the Windows speech synthesizer (System.Speech / SAPI).

The text travels in an environment variable, never inside the PowerShell command string, so spoken text
cannot become code. Children get a scrubbed environment: no VOID tokens ever reach a tool process.
"""

from __future__ import annotations

import os
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path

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


class Speaker:
    """Speaks text aloud through the default output device. One utterance at a time; stop is immediate."""

    def __init__(self, on_finish: Callable[[], None] | None = None) -> None:
        self._proc: subprocess.Popen[bytes] | None = None
        self._lock = threading.Lock()
        self._on_finish = on_finish
        self._generation = 0

    @property
    def speaking(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def start(self, text: str) -> None:
        self.stop()
        with self._lock:
            self._generation += 1
            generation = self._generation
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        self._proc = subprocess.Popen(  # noqa: S603
            [_powershell(), "-NoProfile", "-Command", _SPEAK_PS],
            env=_child_env({"VOID_TTS_TEXT": text}),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
        proc = self._proc

        def watch() -> None:
            proc.wait()
            with self._lock:
                current = self._generation
            if current == generation and self._on_finish is not None:
                self._on_finish()

        threading.Thread(target=watch, daemon=True, name="void-tts-watch").start()

    def stop(self) -> None:
        with self._lock:
            self._generation += 1
        proc, self._proc = self._proc, None
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
