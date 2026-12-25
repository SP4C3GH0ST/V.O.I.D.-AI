"""Voice state for the API: listening, spoken replies, mute, and open-microphone conversations the owner can interrupt.

Every transition is an event on the normal stream, so the brain and the UI show the same truth.
Transcripts and spoken text are never put into events or audit records.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import Awaitable, Callable
from concurrent.futures import Future, wait
from typing import Any

import numpy as np
from sqlalchemy.ext.asyncio import AsyncSession

from services.api.events import EventWriter
from void.domain.models import Event, EventType
from void.persistence import repo
from void.settings import Settings
from void.voice import (
    MODEL_FILE,
    MOUTH_FPS,
    EchoPath,
    Recorder,
    Speaker,
    VoiceProfile,
    VoicesTooAlike,
    asr_available,
    device_name,
    interruption,
    learn,
    spare_gpu,
    speech_only,
    transcribe_samples,
    transcribe_words,
    unfinished,
    voice_in,
    wait_for_turn,
    warm_up,
    without_echo,
)
from void.voice.asr import END_SILENCE_S, NO_SPEECH_S
from void.voice.own_map import OwnMap

log = logging.getLogger("void.voice")

ACTOR_VOICE = "voice"
RATE = 16_000
# During a reply the microphone stays open and the last moments are checked this often for the owner's voice.
WATCH_EVERY_S = 0.04
WATCH_WINDOW_S = 3.5
# Clear owner voiceprint looks before cutting the reply (~160ms at WATCH_EVERY_S).
OWNER_CUT_LOOKS = 3
# Energy barge-in is disabled while speaking; residual echo was cutting mid-sentence.
ENERGY_CUT_LOOKS = 40
# Brief AEC settle only — owner STOP must work near the start of a reply.
SPEECH_GRACE_S = 0.50
# If the window that runs a conversation is gone, its microphone does not stay open.
ABANDONED_S = 10.0
# A turn that ends this soon after a reply may be the end of that reply, heard late.
ECHO_TURN_S = 14.0
# Someone who stopped in the middle of a sentence gets longer to finish it.
THINKING_S = 4.8
# After a false alarm the voice stays low for this many looks.
DUCK_LOOKS = 8
# Room / Bluetooth keep sounding after Windows reports silence — must exceed echo path delay.
TAIL_S = 1.0
# Extra beat after TAIL before the next listen, so Whisper never eats the last syllable.
ROOM_DECAY_S = 0.45
# The newest part of a window is what decides who is talking now.
WHO_WINDOW_S = 1.6
# Below this a sound is certainly V.O.I.D. itself; between here and 0 it is not certain enough to act on.
CLEARLY_NOT_OWNER = -0.12
# Voiceprint talk-over cut: any positive owner margin (profile threshold already applied).
OWNER_CUT_MARGIN = 0.0
# After a question of V.O.I.D.'s own (e.g. "Shall I read it?"), wait this long for a reply.
ANSWER_S = 10.0
# Keep this much of the mic buffer when starting the next turn (instant barge-in).
KEEP_LISTEN_S = 4.0
# How often to run Whisper during a reply when looking for a stop-word (seconds).
ASR_BARGE_S = 0.35
# How often to fold confirmed TTS echo into the live VOID voice map.
OWN_MAP_EVERY_S = 0.25
# Setup: longer read so pitch + volume range is captured; wait up to two minutes.
LEARN_SPEECH_S = 28.0
LEARN_LIMIT_S = 120.0
SAMPLE = (
    "Now I will talk for a little while, so that I can learn how my own voice sounds in this room at this volume "
    "and pitch. Please stay completely quiet until I have finished. "
    "The lighthouse stood on the last rock before the open sea, and its keeper had counted every storm for thirty "
    "years. On clear nights he could see the lamps of passing ships, and he gave each of them a name. "
    "One evening a small boat came out of the fog without any light at all. He rang the bell, he turned the great "
    "lamp towards the water, and he waited. The wind rose, the bell rang again, and still the boat drifted closer. "
    "That is enough for me to learn my own note. Thank you. Please remain silent a moment longer."
)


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
        echo = EchoPath()
        self._echo = echo
        self._said = ""
        self._speaker = Speaker(
            settings.tts_root,
            settings.tts_voice,
            self._speaker_changed,
            self._speaker_changed,
            self._mouth_moves,
            echo,
        )
        self._recorder = Recorder(echo)
        self._speaker_model = settings.speaker_root / MODEL_FILE
        self._profile = VoiceProfile.load(settings.voice_profile_path, self._speaker_model)
        self._own = OwnMap(self._speaker_model)
        if self._profile is not None:
            self._own.seed(self._profile.own)
        self._learned: np.ndarray | None = None
        self._asr_name = settings.asr_model
        self._muted = False
        self._listening = False
        self._replying = False
        self._watcher: asyncio.Task[None] | None = None
        self._interrupting: asyncio.Task[None] | None = None
        self._carried = self._was_carried = False
        self._last_user = ""
        self.on_interrupt: Callable[[], Awaitable[None]] | None = None
        # Optional: persist "I said X not Y" into the speech lexicon DB.
        self.teach_speech: Callable[[str, str], str] | None = None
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
            "asr_model": self._asr_name,
            "asr_available": self._asr_available,
            "tts_available": True,
            "tts_voice": self._speaker.voice_name,
            "knows_owner": self._profile is not None,
            "voices": self._profile.names() if self._profile is not None else [],
            "can_learn": self._asr_available and self._speaker_model.is_file(),
        }

    def preload(self) -> None:
        """Have both speech models ready, so the first conversation is as quick as the rest."""
        self._speaker.warm_up()
        if self._asr_loader is None and self._asr_available:
            self._asr_loader = warm_up(self._settings.asr_root, self._asr_name)

    def speech_ready(self) -> bool:
        """True when recognition can take a turn without a cold load (or when warm-up was never started)."""
        if not self._asr_available:
            return True
        if self._asr_loader is None:
            return True
        return self._asr_loader.done()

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
        if state != "speaking" and (report := self._echo.report()):
            log.info("%s", report)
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

    @property
    def engaged(self) -> bool:
        """The owner is using the voice, or has muted it: not the moment to say something else."""
        return (
            self._muted
            or self._listening
            or self._replying
            or self._turn is not None
            or self._recorder.recording
            or self._speaker.busy
        )

    async def ask(self, question: str) -> str | None:
        """Say a question and listen for a short answer. None when there was none, or something else began."""
        if self.engaged:
            return None
        await self.speak(question)
        speaking = self._speaker.utterance
        while self._speaker.busy:  # noqa: ASYNC110
            await asyncio.sleep(0.1)
        await self._wait_for_silence()
        # Stopped, or replaced by something the owner started.
        if self.engaged or self._speaker.utterance != speaking or not self._speaker.finished:
            return None
        if not self._asr_available:
            return None
        await self.listen_start()
        cancel = self._turn = threading.Event()
        heard = False
        try:
            heard = await asyncio.to_thread(self._wait_for_answer, cancel)
        finally:
            self._turn = None
            if cancel.is_set() or not heard:
                await self._discard_recording()
        if cancel.is_set() or not heard:
            return None
        audio = await asyncio.to_thread(self._recorder.stop)
        self._listening = False
        await self._emit(self.state)
        if not await self._is_owner(audio):
            return None
        return without_echo(await self._transcribe(audio), question) or None

    def _wait_for_answer(self, cancel: threading.Event) -> bool:
        return wait_for_turn(self._recorder.snapshot, cancel, no_speech_s=ANSWER_S)

    async def set_low_power(self, on: bool) -> None:
        spare_gpu(on)
        self._asr_name = self._settings.asr_low_power_model if on else self._settings.asr_model
        if self._asr_loader is not None:
            # Something was loaded already: exchange it now, so that the GPU is free and the next turn is quick.
            self._asr_loader = warm_up(self._settings.asr_root, self._asr_name)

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
        self._said, self._was_carried = self._speaker.utterance_text() or self._speaker.aloud(30), False
        self._listening = True
        await self._emit("listening")

    async def listen_stop(self) -> str:
        if not self._listening:
            raise VoiceBusy("not listening")
        if self._turn is not None:
            raise VoiceBusy("a voice conversation is using the microphone")
        return await self._finish_listening()

    async def listen_turn(self, *, conversation: bool = False) -> tuple[str, str]:
        """One hands-free turn: listen until the owner pauses. Returns the text and why listening ended.

        In a conversation the microphone stays open afterwards, so that the owner can talk over the reply. What
        was said then becomes the start of the next turn.
        """
        if self._recorder.recording and not self._listening:
            await self._continue_listening()
        else:
            await self.listen_start()
        cancel = self._turn = threading.Event()
        text = ""
        try:
            if conversation:
                heard, text = await self._hear(cancel)
            else:
                heard = await asyncio.to_thread(wait_for_turn, self._recorder.snapshot, cancel)
        finally:
            self._turn = None
            if cancel.is_set() or not self._listening:
                await self._discard_recording()
        if cancel.is_set():
            return "", "cancelled"
        if not conversation:
            if not heard:
                await self._discard_recording()
                return "", "silence"
            return await self._finish_listening(), "speech"
        self._recorder.drop_before(len(self._recorder.snapshot()))
        self._carried = False
        self._listening = False
        self._watcher = asyncio.create_task(self._watch(), name="voice-watch")
        await self._emit(self.state)
        return (text, "speech") if heard else ("", "silence")

    async def _hear(self, cancel: threading.Event) -> tuple[bool, str]:
        """Wait for something an allowed person said. One voice holds the floor until the sentence ends."""
        began, said, carried = time.monotonic(), self._said, self._was_carried
        locked: str | None = None
        while True:
            # Barge-in already put speech in the buffer — finish that utterance, do not wait for a new one.
            heard = await asyncio.to_thread(
                wait_for_turn,
                self._recorder.snapshot,
                cancel,
                seed_heard=carried,
                no_speech_s=2.5 if carried else NO_SPEECH_S,
                end_silence_s=max(2.5, END_SILENCE_S * 0.75) if carried else END_SILENCE_S,
            )
            if cancel.is_set() or not heard:
                return False, ""
            audio = self._recorder.snapshot()
            who = await self._who_speaking(audio)
            # Cut-in was already accepted as the owner; do not discard it as "self" echo.
            if who == "" and not carried:
                self._recorder.drop_before(len(audio))
                continue
            if locked is None and who:
                locked = who
            elif locked is not None and who and who != locked:
                log.info("holding for %s; ignored %s until the sentence ends", locked, who)
                self._recorder.drop_before(len(audio))
                continue
            text = await self._transcribe(audio)
            # Keep waiting through mid-sentence pauses and unfinished clauses — do not cut long speech short.
            waits = 0
            while unfinished(text) and waits < 6 and not cancel.is_set():
                waits += 1
                await asyncio.to_thread(self._wait_longer, cancel)
                audio = self._recorder.snapshot()
                who = await self._who_speaking(audio)
                if (who == "" and not carried) or (locked is not None and who and who != locked):
                    if who and locked and who != locked:
                        log.info("holding for %s; ignored %s", locked, who)
                    break
                text = await self._transcribe(audio)
            # Barge-in is already non-echo (watcher filtered it). Echo strip only after a clean handoff.
            if not carried and time.monotonic() - began < ECHO_TURN_S:
                text = without_echo(text, said)
            if text:
                return True, text
            log.info("ignored a sound that was not an allowed person speaking")
            self._recorder.drop_before(len(audio))
            carried = False

    async def _who_speaking(self, audio: np.ndarray) -> str | None:
        """Allowed speaker name, None when too short to judge, or "" when not allowed."""
        self_hit = await asyncio.to_thread(
            self._own.is_self,
            audio,
            owner=None if self._profile is None else self._profile.owner,
        )
        if self_hit is True:
            log.info("ignored VOID's own voice (live signature)")
            return ""
        if self._profile is None:
            return None
        margin = await asyncio.to_thread(self._profile.margin, audio)
        if margin is not None and margin <= 0:
            log.info("ignored a voice that is not allowed (%.2f)", margin)
            return ""
        # A bare "yes" is too short to name. Believed once V.O.I.D. is silent.
        if margin is None:
            return None
        return await asyncio.to_thread(self._profile.who, audio) or "owner"

    async def _is_owner(self, audio: np.ndarray) -> bool:
        """Whether a whole turn is an allowed voice. Without a learned voice, whoever talks is taken."""
        return await self._who_speaking(audio) != ""

    async def _wait_for_silence(self) -> None:
        """Until the last of V.O.I.D.'s own voice has left the room."""
        while (left := TAIL_S - self._speaker.silent_for) > 0:  # noqa: ASYNC110
            await asyncio.sleep(min(left, 0.1))
        await asyncio.sleep(ROOM_DECAY_S)

    def _wait_longer(self, cancel: threading.Event) -> None:
        wait_for_turn(self._recorder.snapshot, cancel, end_silence_s=THINKING_S)

    async def _continue_listening(self) -> None:
        """The next turn of a conversation, with the microphone already open."""
        await self._end_watch()
        self._replying = False
        self._said = self._speaker.utterance_text() or self._speaker.aloud(30)
        await asyncio.to_thread(self._speaker.stop)
        self._was_carried = self._carried
        # Mark listening immediately so the UI does not lag a beat behind the mic.
        self._listening = True
        await self._emit("listening")
        if not self._carried:
            # If the owner is already talking, skip the post-reply quiet wait.
            audio = self._recorder.snapshot()
            recent = audio[-int(0.35 * RATE) :] if len(audio) else audio
            talking = bool(len(recent) and voice_in(recent))
            if not talking:
                await self._wait_for_silence()
                # Drop room echo that landed while we waited — never feed it to Whisper.
                self._recorder.drop_before(len(self._recorder.snapshot()))
                audio = self._recorder.snapshot()
            keep = int(KEEP_LISTEN_S * RATE)
            self._recorder.drop_before(max(0, len(audio) - keep))
        self._carried = False

    async def _end_watch(self) -> None:
        task, self._watcher = self._watcher, None
        if task is not None and task is not asyncio.current_task():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _watch(self) -> None:
        """Always listening during a reply. Prefer finishing speech over false barge-in.

        VOID must never cut itself off. Cuts require (1) AEC residual that looks like a second talker,
        (2) a strong owner voiceprint, and optionally (3) a stop-word — never Whisper-on-echo alone.
        """
        settings = self._settings
        idle, ducked, owner_looks, last_asr, last_own = 0.0, 0, 0, 0.0, 0.0
        speak_started = 0.0
        was_playing = False
        while True:
            await asyncio.sleep(WATCH_EVERY_S)
            playing = self._speaker.speaking
            if playing and not was_playing:
                speak_started = time.monotonic()
                owner_looks = 0
            was_playing = playing
            idle = 0.0 if (self._replying or playing) else idle + WATCH_EVERY_S
            if idle > ABANDONED_S:
                await self.cancel()
                return
            self._recorder.drop_before(max(0, len(self._recorder.snapshot()) - int(WATCH_WINDOW_S * RATE)))
            audio = self._recorder.snapshot()
            if not playing or len(audio) < RATE // 2:
                continue
            age = time.monotonic() - speak_started
            in_grace = age < SPEECH_GRACE_S
            margin: float | None = None
            owner = False
            found: tuple[float, bool] | None = None
            try:
                recent = audio[-int(WHO_WINDOW_S * RATE) :]
                voice = await asyncio.to_thread(voice_in, audio[-RATE // 2 :])
                now = time.monotonic()
                residual = self._echo.owner_talking()
                self_hit = await asyncio.to_thread(
                    self._own.is_self,
                    recent,
                    owner=None if self._profile is None else self._profile.owner,
                )
                if self._profile is not None and voice:
                    margin = await asyncio.to_thread(self._profile.margin, recent)
                # Grow VOID's live signature from confirmed echo only — never during grace (owner STOP).
                if (
                    voice
                    and now - last_own >= OWN_MAP_EVERY_S
                    and not residual
                    and not in_grace
                    and (margin is not None and margin <= CLEARLY_NOT_OWNER or self_hit is True)
                ):
                    last_own = now
                    await asyncio.to_thread(self._own.note_echo, recent)
                # Stop-words must work even without a strong voiceprint / residual (short "STOP").
                if found is None and voice and not in_grace and now - last_asr >= ASR_BARGE_S:
                    last_asr = now
                    heard = await asyncio.to_thread(
                        transcribe_words,
                        recent,
                        settings.asr_root,
                        self._asr_name,
                        profile=None,  # do not wipe a short STOP clip
                    )
                    hit = interruption(heard, self._speaker.aloud(12))
                    # Reject only when it is clearly VOID echo and not talk-over.
                    echo_only = self_hit is True and not residual and (
                        margin is None or margin <= CLEARLY_NOT_OWNER
                    )
                    if hit is not None and hit[1] is True and not echo_only:
                        found = hit
                if in_grace:
                    owner_looks = 0
                    self._speaker.duck(False)
                    if found is None:
                        continue
                elif self._profile is not None and voice:
                    if margin is not None and margin <= CLEARLY_NOT_OWNER:
                        owner_looks = 0
                    else:
                        owner = margin is not None and margin > OWNER_CUT_MARGIN
                        # Residual supports talk-over; do not hard-veto when residual is low (loud speaker).
                        if owner and self_hit is not True:
                            owner_looks += 1
                            if found is None and owner_looks >= OWNER_CUT_LOOKS and (residual or owner_looks >= OWNER_CUT_LOOKS + 2):
                                found = (max(0.0, len(audio) / RATE - WHO_WINDOW_S), False)
                        else:
                            owner_looks = 0
                else:
                    # No profile: stop-words above still work; no voiceprint cut.
                    owner_looks = 0
                loud = owner or (found is not None)
                ducked = DUCK_LOOKS if loud else max(0, ducked - 1)
                self._speaker.duck(ducked > 0)
            except Exception:
                log.exception("could not listen for an interruption")
                continue
            if found is None:
                continue
            start, order = found
            # Ghost barge while research is still silent (no TTS yet) — keep looking up; do not cancel.
            if not order and not self._speaker.utterance_text() and not self._speaker.aloud(30):
                log.info("ignored barge during silent research")
                owner_looks = 0
                continue
            self._recorder.drop_before(max(0, int((start - 0.35) * RATE)))
            self._carried = True
            self._interrupting, self._watcher = self._watcher, None
            self._replying = False
            why = "stop" if order else "voiceprint"
            log.info("interrupted via %s%s", why, "" if margin is None else f" ({margin:.2f})")
            if report := self._echo.report():
                log.info("%s", report)
            await self._write(EventType.VOICE_STATE_CHANGED, {"state": "idle", "interrupted": True})
            await asyncio.to_thread(self._speaker.stop)
            if self.on_interrupt is not None:
                await self.on_interrupt()
            return

    async def cancel(self) -> None:
        """Stop speech, close the microphone and drop any recording, untranscribed."""
        await self._end_watch()
        self._replying = self._carried = False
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
        return await self._transcribe(audio)

    async def _transcribe(self, audio: Any) -> str:
        """Recognize the owner only: echo-cleaned audio, owner voice filter, then phrase repair."""
        settings = self._settings
        text = await asyncio.to_thread(
            transcribe_samples,
            audio,
            RATE,
            settings.asr_root,
            self._asr_name,
            profile=self._profile,
        )
        from void.runtime.file_intent import correct_asr
        from void.voice.lexicon import parse_correction

        fixed = correct_asr(text, said=self._said or "", prior=self._last_user)
        if fixed:
            self._last_user = fixed
            pair = parse_correction(fixed)
            if pair and self.teach_speech is not None:
                try:
                    self.teach_speech(pair[0], pair[1])
                    log.info("auto-learned speech correction: %r → %r", pair[0], pair[1])
                except Exception:
                    log.exception("could not save speech correction")
        return fixed

    async def _open_for_setup(self, *, keep_raw: bool = False) -> threading.Event:
        if not self._asr_available or not self._speaker_model.is_file():
            raise VoiceError("voice setup needs the voice model: run scripts\\setup_voice.py")
        if self._muted:
            raise VoiceMuted("voice is muted")
        if self._listening or self._recorder.recording:
            raise VoiceBusy("end the voice conversation first")
        await asyncio.to_thread(self._speaker.stop)
        await self._wait_for_silence()
        try:
            await asyncio.to_thread(self._recorder.start, keep_raw=keep_raw)
        except Exception as e:
            raise VoiceError(f"microphone could not be opened: {type(e).__name__}") from e
        cancel = self._turn = threading.Event()
        self._listening = True
        await self._emit("listening")
        return cancel

    async def learn_owner(self) -> bool:
        """Setup, first half: the owner reads aloud. The sound stays in memory until the second half. False when
        cancelled."""
        cancel = await self._open_for_setup()
        audio = np.zeros(0, dtype=np.float32)
        try:
            began = time.monotonic()
            while not cancel.is_set():
                await asyncio.sleep(0.5)
                audio = self._recorder.snapshot()
                spoken = len(await asyncio.to_thread(speech_only, audio)) / RATE
                if spoken >= LEARN_SPEECH_S:
                    break
                if time.monotonic() - began > LEARN_LIMIT_S:
                    raise VoiceError(
                        f"I heard only {spoken:.0f} seconds of your voice. Try again, a bit louder."
                    )
        finally:
            self._turn = None
            await self._discard_recording()
        if cancel.is_set():
            return False
        self._learned = audio
        return True

    async def learn_own(self) -> bool:
        """Setup, second half: V.O.I.D. talks and hears itself. Then both voices are told apart, or it says why
        not."""
        if self._learned is None:
            raise VoiceError("read the sentences aloud first")
        cancel = await self._open_for_setup(keep_raw=True)
        try:
            await asyncio.to_thread(self._speaker.start, SAMPLE)
            while not cancel.is_set() and self._speaker.busy:  # noqa: ASYNC110
                await asyncio.sleep(0.1)
            await asyncio.sleep(TAIL_S)
            clean, raw = self._recorder.snapshot(), self._recorder.raw()
            if report := self._echo.report():
                log.info("setup: %s", report)
        finally:
            self._turn = None
            await self._discard_recording()
        if cancel.is_set():
            return False
        owner, self._learned = self._learned, None
        try:
            profile = await asyncio.to_thread(learn, owner, [raw, clean], self._speaker_model)
        except VoicesTooAlike as e:
            raise VoiceError(str(e)) from e
        await asyncio.to_thread(profile.save, self._settings.voice_profile_path)
        self._profile = profile
        self._own.seed(profile.own)
        log.info(
            "setup: voices told apart by %.2f; owner note %.0f Hz / %.0f dB; own note %.0f Hz / %.0f dB",
            profile.gap,
            profile.owner_pitch_hz,
            profile.owner_level_db,
            profile.own_pitch_hz,
            profile.own_level_db,
        )
        return True

    async def forget_owner(self) -> None:
        self._profile = self._learned = None
        self._own = OwnMap(self._speaker_model)
        await asyncio.to_thread(self._settings.voice_profile_path.unlink, missing_ok=True)

    async def learn_person(self, name: str) -> bool:
        """Add another allowed voice. They read the same sentences the owner did. False when cancelled."""
        if self._profile is None:
            raise VoiceError("teach V.O.I.D. your voice first")
        cancel = await self._open_for_setup()
        audio = np.zeros(0, dtype=np.float32)
        try:
            began = time.monotonic()
            while not cancel.is_set():
                await asyncio.sleep(0.5)
                audio = self._recorder.snapshot()
                spoken = len(await asyncio.to_thread(speech_only, audio)) / RATE
                if spoken >= LEARN_SPEECH_S:
                    break
                if time.monotonic() - began > LEARN_LIMIT_S:
                    raise VoiceError(
                        f"I heard only {spoken:.0f} seconds. Have them read a bit louder and try again."
                    )
        finally:
            self._turn = None
            await self._discard_recording()
        if cancel.is_set():
            return False
        try:
            profile = await asyncio.to_thread(self._profile.with_person, name, audio)
        except VoicesTooAlike as e:
            raise VoiceError(str(e)) from e
        await asyncio.to_thread(profile.save, self._settings.voice_profile_path)
        self._profile = profile
        log.info("added voice %r", name.strip())
        return True

    async def forget_person(self, name: str) -> None:
        if self._profile is None:
            raise VoiceError("no voices are known yet")
        try:
            profile = self._profile.without_person(name)
        except VoicesTooAlike as e:
            raise VoiceError(str(e)) from e
        await asyncio.to_thread(profile.save, self._settings.voice_profile_path)
        self._profile = profile

    async def set_muted(self, muted: bool) -> dict[str, Any]:
        if muted:
            self._muted = True
            await self.cancel()
        else:
            self._muted = False
            await self._emit(self.state)
        return self.status()

    async def shutdown(self) -> None:
        await self._end_watch()
        if self._turn is not None:
            self._turn.set()
        await asyncio.to_thread(self._speaker.stop)
        await asyncio.to_thread(self._recorder.stop)
        self._listening = False
        if self._asr_loader is not None:
            # Leaving while the GPU is loading the model would crash.
            await asyncio.to_thread(wait, [self._asr_loader], 60)
