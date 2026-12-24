"""Voice state for the API: push-to-talk listening, spoken replies, mute and barge-in.

Every transition is an event on the normal stream, so the brain and the UI show the same truth.
Transcripts and spoken text are never put into events or audit records.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from services.api.events import EventWriter
from void.domain.models import Event, EventType
from void.persistence import repo
from void.settings import Settings
from void.voice import (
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
        self._speaker = Speaker(settings.tts_root, settings.tts_voice, self._speaker_finished)
        self._recorder = Recorder()
        self._muted = False
        self._listening = False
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

    async def _emit(self, state: str) -> None:
        async def tx(s: AsyncSession) -> tuple[None, list[Event]]:
            event = await repo.append_event(
                s, EventType.VOICE_STATE_CHANGED, actor=ACTOR_VOICE, payload={"state": state}
            )
            return None, [event]

        try:
            await self._writer.write(tx)
        except Exception:
            log.exception("could not record voice state %s", state)

    def _speaker_finished(self) -> None:
        if self._loop is not None:
            asyncio.run_coroutine_threadsafe(self._emit(self.state), self._loop)

    async def speak(self, text: str) -> None:
        if self._muted:
            raise VoiceMuted("voice is muted")
        if self._listening:
            raise VoiceBusy("recording in progress")
        # Announced first, so "speaking" always precedes the "idle" that ends it.
        await self._emit("speaking")
        await asyncio.to_thread(self._speaker.start, text)

    async def stop_speaking(self) -> None:
        await asyncio.to_thread(self._speaker.stop)
        await self._emit(self.state)

    async def listen_start(self) -> None:
        if not self._asr_available:
            raise VoiceError("speech recognition is not available (faster-whisper/sounddevice missing)")
        if self._muted:
            raise VoiceMuted("voice is muted")
        if self._listening:
            raise VoiceBusy("already listening")
        if self._speaker.speaking:
            await asyncio.to_thread(self._speaker.stop)
        warm_up(self._settings.asr_root, self._settings.asr_model)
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
