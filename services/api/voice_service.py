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
    TalkingOver,
    VoiceProfile,
    VoicesTooAlike,
    answer_to,
    asr_available,
    device_name,
    interruption,
    learn,
    release_gpu,
    spare_gpu,
    speech_only,
    speech_spans,
    spotter,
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
# Room / Bluetooth keep sounding after Windows reports silence — must exceed echo path delay.
TAIL_S = 1.0
# Extra beat after TAIL before the next listen, so Whisper never eats the last syllable.
ROOM_DECAY_S = 0.45
# How long the walls keep an echo going once its own way through the room is over.
REVERB_S = 0.3
# Speech that ended less than this ago is still going on.
STILL_S = 0.15
# The newest part of a window is what decides who is talking now.
WHO_WINDOW_S = 1.6
# After a question of V.O.I.D.'s own (e.g. "Shall I read it?"), wait this long for a reply.
ANSWER_S = 10.0
# Keep this much of the mic buffer when starting the next turn (instant barge-in).
KEEP_LISTEN_S = 4.0
# How often to run Whisper during a reply when looking for a stop-word (seconds).
ASR_BARGE_S = 0.35
# Looks for "stop" at most this often, so the GPU stays free enough for the reply being written.
SPOT_EVERY_S = 0.1
# How often to fold confirmed TTS echo into the live VOID voice map.
OWN_MAP_EVERY_S = 0.25
# Setup: longer read so pitch + volume range is captured. The read ends only once the owner has gone quiet (or
# pressed Done), never in the middle of a sentence.
LEARN_SPEECH_S = 28.0
LEARN_MIN_S = 15.0
LEARN_LIMIT_S = 240.0
LEARN_QUIET_S = 2.5
COMMANDS = ("stop", "wait", "hold on", "void stop")
COMMANDS_MIN_S = 2.0
COMMANDS_QUIET_S = 2.5
COMMANDS_LIMIT_S = 60.0
# The microphone hears V.O.I.D.'s speaker louder than this: a normal-voice "stop" may be lost under it.
LOUD_ECHO_DB = -22.0
# Never contains an order itself: an order V.O.I.D. is saying is taken for its own echo.
STOP_TEST = (
    "This is the interruption test. I am going to keep talking for a while, and you can cut me off at any moment, "
    "in your normal voice, as if I were going on too long. Do not wait for me to finish a sentence. The lighthouse "
    "keeper counted every storm for thirty years, and he gave every passing ship a name. On clear nights he could "
    "see their lamps far out on the water, and on foggy nights he rang the bell until morning. If you can still "
    "hear me, I have not heard you yet, so say it again, a little more clearly."
)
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
        self._asked = False
        self._low_power = False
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
        self._finish = threading.Event()
        self._check: tuple[bool, str] | None = None
        """Whether the last voice-test step went well, and what it found, for the setup screen."""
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
            "check": None if self._check is None else self._check[1],
            "check_ok": None if self._check is None else self._check[0],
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
        self._asked = False
        if not self._muted:
            await asyncio.to_thread(self._speaker.begin)
            self._replying = True

    def expect_answer(self) -> None:
        """The reply ends in a question with choices. An answer repeats its words, so it is not an echo."""
        self._asked = True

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

    async def room_for_model(self, large: bool) -> bool:
        """Free the recognizer's VRAM for gpt-oss. Put recognition back on the GPU for the smaller chat model."""
        if large:
            try:
                return await asyncio.to_thread(release_gpu)
            except Exception:
                log.info("speech recognizer GPU release failed", exc_info=True)
                return False
        if self._low_power:
            return False
        spare_gpu(False)
        return False

    async def set_low_power(self, on: bool) -> None:
        self._low_power = on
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
            if conversation and self._speaker.silent_for < TAIL_S:
                await self._let_the_room_settle()  # the greeting was spoken a moment ago
        if not self._listening:
            return "", "cancelled"  # ended while the room was settling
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
                if not await asyncio.to_thread(self._wait_longer, cancel):
                    break  # that was all of it
                audio = self._recorder.snapshot()
                who = await self._who_speaking(audio)
                if (who == "" and not carried) or (locked is not None and who and who != locked):
                    if who and locked and who != locked:
                        log.info("holding for %s; ignored %s", locked, who)
                    break
                text = await self._transcribe(audio)
            # Barge-in is already non-echo (watcher filtered it). Echo strip only after a clean handoff.
            if not carried and time.monotonic() - began < ECHO_TURN_S:
                text = answer_to(text, said) if self._asked else without_echo(text, said)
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

    async def _let_the_room_settle(self) -> None:
        """Wait until V.O.I.D.'s own voice has gone and drop it, but keep a quick answer given meanwhile."""
        await self._wait_for_silence()
        audio = self._recorder.snapshot()
        keep = await asyncio.to_thread(self._answered_early, audio)
        self._recorder.drop_before(len(audio) - keep)

    def _answered_early(self, audio: np.ndarray) -> int:
        """How many of the newest samples to keep: someone began to speak while the room was still settling."""
        since = min(len(audio), int(min(self._speaker.silent_for, TAIL_S + ROOM_DECAY_S + 0.3) * RATE))
        if since <= 0:
            return 0
        # Speech that goes on after V.O.I.D.'s own voice has died away is someone's answer, even a short "yes".
        # While its way through the room is unknown, only speech that is still going on now is.
        clear = self._echo.clear_for()
        proof = STILL_S if clear is None else max(STILL_S, clear - REVERB_S)
        for start, end in speech_spans(audio[-since:]):
            if since - end < proof * RATE:
                return min(since, since - start + int(0.1 * RATE))
        return 0

    def _wait_longer(self, cancel: threading.Event) -> bool:
        """Give someone who is thinking time to go on. False when nothing more was said."""
        before = len(self._recorder.snapshot())
        wait_for_turn(self._recorder.snapshot, cancel, end_silence_s=THINKING_S, seed_heard=True)
        return bool(speech_spans(self._recorder.snapshot()[before:]))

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
                await self._let_the_room_settle()
                audio = self._recorder.snapshot()
            keep = int(KEEP_LISTEN_S * RATE)
            self._recorder.drop_before(max(0, len(audio) - keep))
        self._carried = False

    async def _end_watch(self) -> None:
        task, self._watcher = self._watcher, None
        if task is not None and task is not asyncio.current_task():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    def _soft(self) -> np.ndarray:
        """The microphone with the echo removed but not gated — a quiet "stop" survives in it."""
        take = getattr(self._recorder, "soft_snapshot", None)
        return take() if take is not None else self._recorder.snapshot()

    async def _watch(self) -> None:
        """Always listening during a reply. "Stop" (and the like) cuts at once; other talk-over needs the voiceprint.

        The reply keeps one volume while this looks. Lowering it on a hunch made the voice go up and down, because
        an echo or another person in the room looks like the owner for a moment (docs/PROGRESS.md, H14).

        A small recognizer reads the last second and a half of the ungated microphone several times a second on its
        own thread. Words V.O.I.D. itself is saying are ignored, so its echo can never stop it; an order it is not
        saying can only have come from the room.
        """
        settings = self._settings
        idle, last_own, last_look = 0.0, 0.0, 0.0
        talking_over = TalkingOver()
        speak_started = 0.0
        was_playing = False
        spot: Future[list[tuple[str, float, float]]] | None = None
        spot_said = ""
        use_spotter = spotter.on_gpu() or spotter.available(settings.asr_root)
        if use_spotter and not spotter.on_gpu():
            spotter.warm_up(settings.asr_root)
        last_spot = 0.0
        while True:
            await asyncio.sleep(WATCH_EVERY_S)
            playing = self._speaker.speaking
            if playing and not was_playing:
                speak_started = time.monotonic()
                talking_over.reset()
            was_playing = playing
            idle = 0.0 if (self._replying or playing) else idle + WATCH_EVERY_S
            if idle > ABANDONED_S:
                await self.cancel()
                return
            self._recorder.drop_before(max(0, len(self._recorder.snapshot()) - int(WATCH_WINDOW_S * RATE)))
            audio = self._soft()
            if not playing or len(audio) < RATE // 2:
                continue
            age = time.monotonic() - speak_started
            in_grace = age < SPEECH_GRACE_S
            margin: float | None = None
            found: tuple[float, bool] | None = None
            try:
                # 1) The stop-word listener: collect its answer, then start the next look straight away.
                if spot is not None and spot.done():
                    try:
                        heard = spot.result()
                    except Exception:
                        log.exception("stop-word listener failed")
                        heard = []
                    spot = None
                    hit = interruption(heard, spot_said) if heard else None
                    if hit is not None and hit[1] is True:
                        found = (max(0.0, len(audio) / RATE - spotter.WINDOW_S + hit[0]), True)
                        log.info("heard an order to stop: %s", " ".join(w for w, *_ in heard)[:80])
                if (
                    use_spotter
                    and spot is None
                    and found is None
                    and time.monotonic() - last_spot >= SPOT_EVERY_S
                ):
                    last_spot = time.monotonic()
                    spot_said = self._speaker.aloud(12)
                    spot = spotter.listen(settings.asr_root, audio)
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
                    and ((margin is not None and margin <= TalkingOver.NOT_OWNER) or self_hit is True)
                ):
                    last_own = now
                    await asyncio.to_thread(self._own.note_echo, recent)
                if not use_spotter and found is None and voice and not in_grace:
                    # No small recognizer on disk: the main one, less often.
                    heard = await asyncio.to_thread(
                        transcribe_words, recent, settings.asr_root, self._asr_name, profile=None
                    )
                    hit = interruption(heard, self._speaker.aloud(12))
                    if hit is not None and hit[1] is True:
                        found = hit
                elapsed, last_look = now - last_look, now
                if in_grace:
                    talking_over.reset()
                    if found is None:
                        continue
                elif self._profile is None:
                    talking_over.reset()  # stop-words above still work; no voiceprint cut
                elif voice and talking_over.look(margin, self_hit, elapsed) and found is None:
                    # They began to speak before they were first noticed.
                    ago = max(WHO_WINDOW_S, talking_over.noticed_s + 1.0)
                    found = (max(0.0, len(audio) / RATE - ago), False)
            except Exception:
                log.exception("could not listen for an interruption")
                continue
            if found is None:
                continue
            start, order = found
            # Ghost barge while research is still silent (no TTS yet) — keep looking up; do not cancel.
            if not order and not self._speaker.utterance_text() and not self._speaker.aloud(30):
                log.info("ignored barge during silent research")
                talking_over.reset()
                continue
            await asyncio.to_thread(self._speaker.stop)
            if spot is not None:
                spot.cancel()
            if order:
                # "Stop" means stop: go quiet and listen afresh — the word itself is not a new request.
                self._recorder.drop_before(len(self._recorder.snapshot()))
                self._carried = False
            else:
                self._recorder.drop_before(max(0, int((start - 0.35) * RATE)))
                use_soft = getattr(self._recorder, "use_soft", None)
                if use_soft is not None:
                    use_soft()
                self._carried = True
            self._interrupting, self._watcher = self._watcher, None
            self._replying = False
            why = "stop" if order else "voiceprint"
            log.info("interrupted via %s%s", why, "" if margin is None else f" ({margin:.2f})")
            if report := self._echo.report():
                log.info("%s", report)
            await self._write(EventType.VOICE_STATE_CHANGED, {"state": "idle", "interrupted": True})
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
        self._finish.clear()
        self._listening = True
        await self._emit("listening")
        return cancel

    def finish_step(self) -> None:
        """The owner pressed Done: end the read as soon as enough was heard."""
        self._finish.set()

    async def _read_aloud(
        self, cancel: threading.Event, *, enough_s: float, least_s: float, quiet_s: float, limit_s: float
    ) -> tuple[np.ndarray, float]:
        """Record until the reader has said `enough_s` seconds and then gone quiet, or pressed Done after `least_s`.

        Never ends while they are still talking: a pause for breath is far shorter than `quiet_s`.
        """
        began = time.monotonic()
        audio, spoken = np.zeros(0, dtype=np.float32), 0.0
        while not cancel.is_set():
            await asyncio.sleep(0.5)
            audio = self._recorder.snapshot()
            spoken = len(await asyncio.to_thread(speech_only, audio)) / RATE
            done = self._finish.is_set()
            if spoken >= enough_s or (done and spoken >= least_s):
                tail = audio[-int(quiet_s * RATE) :]
                if done or (len(audio) > quiet_s * RATE and not await asyncio.to_thread(voice_in, tail)):
                    break
            elif done:
                self._finish.clear()
                self._check = (
                    False,
                    f"Only {spoken:.0f} seconds heard so far — keep reading a little longer.",
                )
                await self._emit("listening")
            if time.monotonic() - began > limit_s:
                if spoken >= least_s:
                    break
                raise VoiceError(f"I heard only {spoken:.0f} seconds of your voice. Try again, a bit louder.")
        return audio, spoken

    async def learn_owner(self) -> bool:
        """Setup, step one: the owner reads the passage. The sound stays in memory until V.O.I.D. has heard itself.
        False when cancelled."""
        self._check = None
        cancel = await self._open_for_setup()
        try:
            audio, spoken = await self._read_aloud(
                cancel,
                enough_s=LEARN_SPEECH_S,
                least_s=LEARN_MIN_S,
                quiet_s=LEARN_QUIET_S,
                limit_s=LEARN_LIMIT_S,
            )
        finally:
            self._turn = None
            await self._discard_recording()
        if cancel.is_set():
            return False
        self._learned = audio
        self._check = (True, f"Heard {spoken:.0f} seconds of your voice.")
        return True

    async def learn_commands(self) -> bool:
        """Setup, step two: the owner says the orders once each. Checks they are understood, and adds them to the
        voiceprint so that a short "stop" is recognised as the owner too."""
        if self._learned is None:
            raise VoiceError("read the passage aloud first")
        cancel = await self._open_for_setup()
        try:
            audio, _spoken = await self._read_aloud(
                cancel,
                enough_s=COMMANDS_MIN_S,
                least_s=0.5,
                quiet_s=COMMANDS_QUIET_S,
                limit_s=COMMANDS_LIMIT_S,
            )
        finally:
            self._turn = None
            await self._discard_recording()
        if cancel.is_set():
            return False
        text = await asyncio.to_thread(
            transcribe_samples, audio, RATE, self._settings.asr_root, self._asr_name, profile=None
        )
        said = " ".join("".join(c for c in w.lower() if c.isalpha()) for w in text.split())
        heard = [c for c in COMMANDS if c in said]
        missed = [c for c in COMMANDS if c not in heard]
        self._learned = np.concatenate([self._learned, audio])
        self._check = (
            not missed,
            "Understood every order: " + ", ".join(f'"{c}"' for c in heard) + "."
            if not missed
            else "Understood "
            + (", ".join(f'"{c}"' for c in heard) or "none")
            + "; not "
            + ", ".join(f'"{c}"' for c in missed)
            + ". Say those a little more clearly next time.",
        )
        log.info("setup: orders understood %d of %d", len(heard), len(COMMANDS))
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
            levels = self._echo.levels() or self._echo.last_levels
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
        if levels is not None:
            heard, left = levels
            log.info("setup: microphone %.0f dB while speaking, %.0f dB after echo removal", heard, left)
            loud = heard > LOUD_ECHO_DB
            self._check = (
                not loud,
                f"My voice reaches your microphone at {heard:.0f} dB and {left:.0f} dB is left after echo removal. "
                + (
                    "That is loud: a normal-voice stop can be lost under it. Turn the speaker down, move it further "
                    "from the microphone, or use headphones."
                    if loud
                    else "That is a good level for hearing you over me."
                ),
            )
        else:
            self._check = (True, "Learned my own voice in this room.")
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

    async def stop_test(self) -> bool:
        """Setup, last step: V.O.I.D. talks and the owner says "stop" over it, in a normal voice. The same listener
        as in a conversation; the result says whether and how fast it stopped. False when cancelled."""
        self.preload()
        if self._asr_loader is not None:
            await asyncio.to_thread(wait, [self._asr_loader], 60)
        cancel = await self._open_for_setup()
        self._echo.levels()
        settings = self._settings
        stopped_after: float | None = None
        spot: Future[list[tuple[str, float, float]]] | None = None
        use_spotter = spotter.on_gpu() or spotter.available(settings.asr_root)
        try:
            await asyncio.to_thread(self._speaker.start, STOP_TEST)
            began = time.monotonic()
            while not cancel.is_set() and self._speaker.busy and stopped_after is None:
                await asyncio.sleep(WATCH_EVERY_S)
                audio = self._soft()
                if not self._speaker.speaking or len(audio) < RATE // 2:
                    continue
                if spot is not None and spot.done():
                    heard = spot.result() if spot.exception() is None else []
                    spot = None
                    hit = interruption(heard, self._speaker.aloud(12)) if heard else None
                    if hit is not None and hit[1] is True:
                        stopped_after = time.monotonic() - began
                        await asyncio.to_thread(self._speaker.stop)
                        break
                if spot is None:
                    spot = (
                        spotter.listen(settings.asr_root, audio)
                        if use_spotter
                        else spotter._worker.submit(
                            transcribe_words,
                            audio[-int(WHO_WINDOW_S * RATE) :],
                            settings.asr_root,
                            self._asr_name,
                            profile=None,
                        )
                    )
        finally:
            self._turn = None
            await asyncio.to_thread(self._speaker.stop)
            await self._discard_recording()
        if cancel.is_set():
            return False
        levels = self._echo.levels() or self._echo.last_levels
        loud = levels is not None and levels[0] > LOUD_ECHO_DB
        if stopped_after is not None:
            self._check = (
                True,
                f"Stopped when you said stop ({stopped_after:.1f} seconds in). Interrupting works.",
            )
        else:
            self._check = (
                False,
                "I did not hear you say stop over my voice. "
                + (
                    "My voice is very loud at your microphone; turn the speaker down or use headphones and try again."
                    if loud
                    else "Try once more, a little closer to the microphone."
                ),
            )
        log.info("setup: stop test %s", "passed" if stopped_after is not None else "missed")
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
        try:
            audio, _spoken = await self._read_aloud(
                cancel,
                enough_s=LEARN_SPEECH_S,
                least_s=LEARN_MIN_S,
                quiet_s=LEARN_QUIET_S,
                limit_s=LEARN_LIMIT_S,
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
