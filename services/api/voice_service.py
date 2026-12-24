"""Voice state for the API: push-to-talk listening, spoken replies, mute and barge-in.

Every transition is an event on the normal stream, so the brain and the UI show the same truth.
Transcripts and spoken text are never put into events or audit records.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from concurrent.futures import Future, wait
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from services.api.events import EventWriter
from void.domain.models import Event, EventType
from void.persistence import repo
from void.settings import Settings
from void.voice import (
    MOUTH_FPS,
    Recorder,
    Speaker,
    asr_available,
    device_name,
    transcribe_samples,
    wait_for_turn,
    warm_up,
)

log = logging.getLogger("void.voice")

ACTOR_VOICE = "voice"


class VoiceError(RuntimeError):
    pass


class VoiceMuted(VoiceError):
    pass


class VoiceBusy(VoiceError):
    pass


class VoiceService:
    def __init__(self, writer: EventWriter, settings: Settings) -> None:
        self._writer = writer
        self._settings = settings
        self._speaker = Speaker(
            settings.tts_root,
            settings.tts_voice,
            self._speaker_changed,
            self._speaker_changed,
            self._mouth_moves,
        )
        self._recorder = Recorder()
        self._muted = False
        self._listening = False
        self._replying = False
        self._asr_loader: Future[Any] | None = None
        self._turn: threading.Event | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._asr_available = asr_available()

    def attach_loop(self) -> None:
        self._loop = asyncio.get_running_loop()

    @property
    def state(self) -> str:
        if self._muted:
            return "muted"
        if self._listening:
            return "listening"
        if self._speaker.speaking:
            return "speaking"
        return "idle"

    def status(self) -> dict[str, Any]:
        return {
            "muted": self._muted,
            "listening": self._listening,
            "speaking": self._speaker.speaking,
            "microphone": device_name(),
            "asr_model": self._settings.asr_model,
            "asr_available": self._asr_available,
            "tts_available": True,
            "tts_voice": self._speaker.voice_name,
        }

    def preload(self) -> None:
        """Have both speech models ready, so the first conversation is as quick as the rest."""
        self._speaker.warm_up()
        if self._asr_loader is None and self._asr_available:
            self._asr_loader = warm_up(self._settings.asr_root, self._settings.asr_model)

    async def _emit(self, state: str) -> None:
        await self._write(EventType.VOICE_STATE_CHANGED, {"state": state})

    async def _write(self, kind: EventType, payload: dict[str, Any]) -> None:
        async def tx(s: AsyncSession) -> tuple[None, list[Event]]:
            return None, [await repo.append_event(s, kind, actor=ACTOR_VOICE, payload=payload)]

        try:
            await self._writer.write(tx)
        except Exception:
            log.exception("could not record %s", kind.value)

    def _mouth_moves(self, track: list[list[int]], at: float) -> None:
        """Mouth shapes for the sentence that becomes audible at `at`. They do not reveal the words."""
        payload = {"fps": MOUTH_FPS, "at_ms": round(at * 1000), "track": track}
        if self._loop is not None:
            asyncio.run_coroutine_threadsafe(self._write(EventType.VOICE_MOUTH, payload), self._loop)

    def _speaker_changed(self) -> None:
        state = self.state
        if self._loop is not None:
            asyncio.run_coroutine_threadsafe(self._emit(state), self._loop)

    async def begin_reply(self) -> None:
        """Speak a reply while the model is still writing it. Silent while muted."""
        if not self._muted:
            await asyncio.to_thread(self._speaker.begin)
            self._replying = True

    def feed_reply(self, text: str) -> None:
        if self._replying:
            self._speaker.feed(text)

    async def end_reply(self, *, completed: bool) -> None:
        if self._replying:
            self._replying = False
            if completed:
                self._speaker.end()
            else:
                await self.stop_speaking()

    async def speak(self, text: str) -> None:
        if self._muted:
            raise VoiceMuted("voice is muted")
        if self._listening:
            raise VoiceBusy("recording in progress")
        await asyncio.to_thread(self._speaker.start, text)

    async def stop_speaking(self) -> None:
        self._replying = False
        await asyncio.to_thread(self._speaker.stop)
        await self._emit(self.state)

    async def listen_start(self) -> None:
        if not self._asr_available:
            raise VoiceError("speech recognition is not available (faster-whisper/sounddevice missing)")
        if self._muted:
            raise VoiceMuted("voice is muted")
        if self._listening:
            raise VoiceBusy("already listening")
        self._replying = False
        await asyncio.to_thread(self._speaker.stop)
        self.preload()
        try:
            await asyncio.to_thread(self._recorder.start)
        except Exception as e:
            raise VoiceError(f"microphone could not be opened: {type(e).__name__}") from e
        self._listening = True
        await self._emit("listening")

    async def listen_stop(self) -> str:
        if not self._listening:
            raise VoiceBusy("not listening")
        if self._turn is not None:
            raise VoiceBusy("a voice conversation is using the microphone")
        return await self._finish_listening()

    async def listen_turn(self) -> tuple[str, str]:
        """One hands-free turn: listen until the owner pauses. Returns the text and why listening ended."""
        await self.listen_start()
        cancel = self._turn = threading.Event()
        try:
            heard = await asyncio.to_thread(wait_for_turn, self._recorder.snapshot, cancel)
        finally:
            self._turn = None
            if cancel.is_set() or not self._listening:
                await self._discard_recording()
        if cancel.is_set():
            return "", "cancelled"
        if not heard:
            await self._discard_recording()
            return "", "silence"
        return await self._finish_listening(), "speech"

    async def cancel(self) -> None:
        """Stop speech and drop any recording, untranscribed."""
        self._replying = False
        await asyncio.to_thread(self._speaker.stop)
        if self._turn is not None:
            self._turn.set()
        await self._discard_recording()

    async def _discard_recording(self) -> None:
        await asyncio.to_thread(self._recorder.stop)
        self._listening = False
        await self._emit(self.state)

    async def _finish_listening(self) -> str:
        audio = await asyncio.to_thread(self._recorder.stop)
        self._listening = False
        await self._emit(self.state)
        settings = self._settings
        return await asyncio.to_thread(
            transcribe_samples, audio, 16_000, settings.asr_root, settings.asr_model
        )

    async def set_muted(self, muted: bool) -> dict[str, Any]:
        if muted:
            self._muted = True
            await self.cancel()
        else:
            self._muted = False
            await self._emit(self.state)
        return self.status()

    async def shutdown(self) -> None:
        if self._turn is not None:
            self._turn.set()
        await asyncio.to_thread(self._speaker.stop)
        await asyncio.to_thread(self._recorder.stop)
        self._listening = False
        if self._asr_loader is not None:
            # Leaving while the GPU is loading the model would crash.
            await asyncio.to_thread(wait, [self._asr_loader], 60)
