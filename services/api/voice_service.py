"""Voice state for the API: listening, spoken replies, mute, and open-microphone conversations the owner can interrupt.

Every transition is an event on the normal stream, so the brain and the UI show the same truth.
Transcripts and spoken text are never put into events or audit records.
"""

from __future__ import annotations

import asyncio
import logging
import math
import threading
import time
from collections.abc import Awaitable, Callable
from concurrent.futures import Future, wait
from dataclasses import replace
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
    Doubt,
    EchoPath,
    Ordered,
    Recorder,
    Speaker,
    TalkingOver,
    VoiceProfile,
    VoicesTooAlike,
    answer_to,
    asr_available,
    device_name,
    from_order,
    goes_on,
    interruption,
    last_voice,
    learn,
    meant_for_void,
    order_given,
    pause_needed,
    read_words,
    release_gpu,
    someone_else,
    spare_gpu,
    speech_only,
    speech_spans,
    spotter,
    transcribe_samples,
    transcribe_words,
    voice_in,
    voice_s,
    wait_for_turn,
    warm_up,
    without_echo,
)
from void.voice.asr import NO_SPEECH_S
from void.voice.echo import to_reference
from void.voice.own_map import OwnMap
from void.voice.tts import synthesize

log = logging.getLogger("void.voice")

ACTOR_VOICE = "voice"
RATE = 16_000
# During a reply the microphone stays open and the last moments are checked this often for the owner's voice.
WATCH_EVERY_S = 0.04
WATCH_WINDOW_S = 3.5
# Brief AEC settle only — owner STOP must work near the start of a reply.
SPEECH_GRACE_S = 0.50
# If the window that runs a conversation is gone, its microphone does not stay open.
ABANDONED_S = 10.0
# A turn that ends this soon after a reply may be the end of that reply, heard late.
ECHO_TURN_S = 14.0
# After this much quiet the words so far are read, while the pause goes on. What was said decides how long the pause
# must be before it is answered (barge.pause_needed), so reading it costs no extra time.
LOOK_SILENCE_S = 0.45
MOST_LOOKS = 40
# This much clear speech on clean sound means that someone is talking; this much quiet means that nobody is.
SPEAKING_S = 0.25
NOBODY_S = 0.4
HOLD_MOST_S = 3.0
_PAIR = ((0.0, 0.15), (0.15, 0.3))
_FAINT_DB = -58.0
# V.O.I.D. has said nothing for this long: it is working, and hears the room as it is.
WORKING_S = 1.2
# What is said this soon after a turn is the rest of that turn.
GOES_ON_S = 2.5
# The end of something said while V.O.I.D. works.
OVERHEARD_PAUSE_S = 0.6
# So much like them that it learns how they sound today.
CERTAIN = 0.6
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
# Looks for "stop" at most this often, so the GPU stays free enough for the reply being written.
SPOT_EVERY_S = 0.1
# How long its own words stay in the room and in what is being read: "steps" said ten seconds ago is no echo of "stop".
ECHO_S = 1.2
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


def _loudness(sound: np.ndarray) -> float:
    return (
        10 * math.log10(float(np.mean(np.square(sound, dtype=np.float64))) + 1e-10) if len(sound) else -100.0
    )


def microphone_advice(raw: np.ndarray) -> tuple[bool, str]:
    """Whether the microphone hears someone well, and what to change when it does not."""
    spans = speech_spans(raw)
    if not spans:
        return False, "I could not measure your microphone."
    talking = np.concatenate([raw[a:b] for a, b in spans])
    edges = [0, *(n for span in spans for n in span), len(raw)]
    rest = np.concatenate([raw[a:b] for a, b in zip(edges[::2], edges[1::2], strict=True)])
    level, noise = _loudness(talking), _loudness(rest) if len(rest) > RATE // 2 else -70.0
    if float(np.mean(np.abs(talking) > 0.98)) > 1e-3:
        return (
            False,
            "Your microphone is turned up so far that it distorts. Lower its level in Windows a little.",
        )
    if level < -50:
        return False, "You are very quiet at the microphone. Sit closer, or raise its level in Windows."
    if level - noise < 12:
        return False, "It is noisy around you. It works, and it works better with less noise in the room."
    return True, f"Your microphone hears you clearly, {level - noise:.0f} dB above the room."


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
            self._own.seed(self._profile.own_voice)
        self._learned: np.ndarray | None = None
        self._finish = threading.Event()
        self._learned_orders: np.ndarray | None = None
        self._trial: asyncio.Event | None = None
        """Set while talking over it is being tried out: nothing is cancelled then."""
        self._cut_after = 0.0
        self.last_speaker: str | None = None
        """Who said the last turn, when that was certain."""
        self._check: tuple[bool, str] | None = None
        """Whether the last voice-test step went well, and what it found, for the setup screen."""
        self._asr_name = settings.asr_model
        self._muted = False
        self._listening = False
        self._replying = False
        self._watcher: asyncio.Task[None] | None = None
        self._interrupting: asyncio.Task[None] | None = None
        self._carried = self._was_carried = False
        self._ordered = False
        """The cut-in was an order, so what is heard before the order is V.O.I.D. itself."""
        self._doubt = Doubt()
        self._last_turn = self._goes_on_from = ""
        self._talk_began: float | None = None
        self._turn_ended = self._own_at = 0.0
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

    @property
    def guest(self) -> str | None:
        """Who said the last turn, when it was somebody other than the owner."""
        return None if self.last_speaker in {None, "owner"} else self.last_speaker

    async def speak(self, text: str) -> None:
        if self._muted:
            raise VoiceMuted("voice is muted")
        if self._listening:
            raise VoiceBusy("recording in progress")
        await asyncio.to_thread(self._speaker.start, text)

    @property
    def engaged(self) -> bool:
        """The owner is using the voice, or has muted it: not the moment to say something else."""
        return self._muted or self.in_use

    @property
    def in_use(self) -> bool:
        """Somebody is talking, or being listened to, right now."""
        return (
            self._listening
            or self._replying
            or self._turn is not None
            or self._recorder.recording
            or self._speaker.busy
        )

    async def ask(self, question: str) -> str | None:
        """Say a question and listen for a short answer, also one given before the question is over. None when there
        was none, or something else began."""
        if self.engaged:
            return None
        if not self._asr_available:
            await self.speak(question)
            return None
        cancel = self._turn = threading.Event()
        self.preload()
        try:
            await asyncio.to_thread(self._recorder.start)
        except Exception:
            log.info("no microphone for an answer", exc_info=True)
            self._turn = None
            await self.speak(question)
            return None
        text = ""
        try:
            await asyncio.to_thread(self._speaker.start, question)
            speaking = self._speaker.utterance
            self._doubt.new_reply()
            cut = await self._listen_over_question(cancel)
            # Stopped, or replaced by something the owner started.
            if self._turn is not cancel or cancel.is_set() or self._speaker.utterance != speaking:
                return None
            if not cut and not self._speaker.finished:
                return None
            self._said, self._was_carried, self._ordered, self._asked = question, cut, False, True
            if not cut:
                await self._let_the_room_settle()
            if self._turn is not cancel or cancel.is_set():
                return None
            self._listening = True
            await self._emit("listening")
            _heard, text = await self._hear(cancel, no_speech_s=ANSWER_S, limit_s=3 * ANSWER_S)
        finally:
            self._asked = False
            if self._turn is cancel:
                self._turn = None
                await self._discard_recording()
        return None if cancel.is_set() else text or None

    async def _listen_over_question(self, cancel: threading.Event) -> bool:
        """While the question is spoken. True when someone answered over it, which ends it."""
        began = time.monotonic()
        while self._speaker.busy and self._turn is cancel and not cancel.is_set():
            await asyncio.sleep(WATCH_EVERY_S)
            now = time.monotonic()
            if now - began < SPEECH_GRACE_S or not self._doubt.someone(self._echo.suspicion(), now):
                continue
            found = await self._hold_and_listen()
            if found is not None:
                await asyncio.to_thread(self._speaker.stop)
                self._recorder.drop_before(max(0, int(found[0] * RATE)))
                self._keep_soft()
                return True
        return False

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
        self._ordered, self._goes_on_from = False, ""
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
        text, self.last_speaker = "", None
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
        self._last_turn = text
        self._watcher = asyncio.create_task(self._watch(), name="voice-watch")
        await self._emit(self.state)
        return (text, "speech") if heard else ("", "silence")

    async def _hear(
        self, cancel: threading.Event, *, no_speech_s: float = NO_SPEECH_S, limit_s: float | None = None
    ) -> tuple[bool, str]:
        """Wait for something an allowed person said. One voice holds the floor until the sentence ends."""
        began, said = time.monotonic(), self._said
        carried, ordered = self._was_carried, self._ordered
        before, self._goes_on_from, self._ordered = self._goes_on_from, "", False
        locked: str | None = None
        while limit_s is None or time.monotonic() - began < limit_s:
            # Barge-in already put speech in the buffer — finish that utterance, do not wait for a new one.
            heard = await asyncio.to_thread(
                wait_for_turn,
                self._recorder.snapshot,
                cancel,
                seed_heard=carried,
                no_speech_s=2.5 if carried else no_speech_s,
                end_silence_s=LOOK_SILENCE_S,
            )
            if cancel.is_set() or not heard:
                break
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
            text = await self._transcribe(audio, settled=False)
            # The pause goes on meanwhile. Whoever speaks again before it is long enough was not finished.
            for _ in range(MOST_LOOKS):
                if not text or cancel.is_set():
                    break
                ended = last_voice(audio, lookback_s=4.0) or len(audio)
                pause = pause_needed(text, len(audio) / RATE)
                if not await asyncio.to_thread(goes_on, self._recorder.snapshot, cancel, ended, pause):
                    break  # that was all of it
                await asyncio.to_thread(
                    wait_for_turn,
                    self._recorder.snapshot,
                    cancel,
                    end_silence_s=LOOK_SILENCE_S,
                    seed_heard=True,
                )
                audio = self._recorder.snapshot()
                who = await self._who_speaking(audio)
                if (who == "" and not carried) or (locked is not None and who and who != locked):
                    if who and locked and who != locked:
                        log.info("holding for %s; ignored %s", locked, who)
                    break
                text = await self._transcribe(audio, settled=False)
            if cancel.is_set():
                break
            text = self._settle(text)
            if ordered:
                text = from_order(text)
            elif not carried and time.monotonic() - began < ECHO_TURN_S:
                text = answer_to(text, said) if self._asked else without_echo(text, said)
            if text:
                self.last_speaker = locked
                return True, f"{before.rstrip(' .')} {text}" if before else text
            log.info("ignored a sound that was not an allowed person speaking")
            self._recorder.drop_before(len(audio))
            carried = ordered = False
            if before:
                break
        # They seemed to go on with what they had said, but there was no more to it: that is still the request.
        return (True, before) if before and not cancel.is_set() else (False, "")

    async def _who_speaking(self, audio: np.ndarray) -> str | None:
        """Who is talking, None when that cannot be told, or "" when it is not for V.O.I.D.

        Only what is plainly its own voice or plainly a stranger is left out. A bare "yes" is too short to tell, and
        a hoarse morning is still the owner: not hearing them is worse than hearing a guest.
        """
        # What it said itself is only heard while it talks and just after.
        own_possible = self._speaker.silent_for < len(audio) / RATE + TAIL_S + ROOM_DECAY_S
        profile = self._profile
        if profile is None:
            if own_possible and await asyncio.to_thread(self._own.is_self, audio, owner=None) is True:
                log.info("ignored VOID's own voice (live signature)")
                return ""
            return None
        heard = await asyncio.to_thread(profile.recognise, audio)
        if heard is None:
            return None
        if own_possible and profile.is_own(heard):
            log.info("ignored VOID's own voice (%.2f, %s %.2f)", heard.own, heard.name, heard.like)
            return ""
        if heard.someone_else:
            log.info("ignored a voice it does not know (%.2f)", heard.like)
            return ""
        if not heard.sure:
            return None
        if heard.like >= CERTAIN and not own_possible and self._profile is profile:
            self._profile = await asyncio.to_thread(profile.heard_again, heard.name, audio)
        return heard.name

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
            if self._echo.suspicion() >= Doubt.NOTICE:
                # Someone is already talking, over the last words of the reply.
                self._keep_from(self._echo.others_since() + 0.2)
            else:
                await self._let_the_room_settle()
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

    def _keep_soft(self) -> None:
        """From here on the recording is the ungated sound, so that a cut-in's first words are not lost."""
        use_soft = getattr(self._recorder, "use_soft", None)
        if use_soft is not None:
            use_soft()

    def _keep_from(self, ago_s: float) -> None:
        """Forget everything heard more than `ago_s` seconds ago."""
        self._recorder.drop_before(max(0, len(self._recorder.snapshot()) - int(ago_s * RATE)))
        self._keep_soft()

    async def _hold_and_listen(self, *, order: bool = False) -> tuple[float, bool] | None:
        """Someone seems to talk over the reply: fall silent and listen without its own voice.

        Continuous speech from anyone it listens to ends the reply, whatever the words are. A knock, a cough, or a
        voice it does not know lets it go on from the word it stopped at. Returns where they began, in seconds of
        the recording, and whether it was an order; None when the reply goes on.

        `order`: a quick look heard "stop" or the like, but no second voice was noticed. It may have been imagined.
        """
        speaker, echo = self._speaker, self._echo
        speaker.hold()
        began, others = time.monotonic(), echo.others_for()
        ago = max(echo.others_since() + 0.12, spotter.WINDOW_S if order else 0.0)
        said = speaker.said_since(ago + ECHO_S)
        onset = max(0, len(self._soft()) - int(ago * RATE))
        found: tuple[float, bool] | None = None
        words: asyncio.Task[list[spotter.Look]] | None = None
        stranger = False
        lively = 0.0
        last = began
        while speaker.held:
            await asyncio.sleep(0.03)
            now = time.monotonic()
            held, step, last = now - began, now - last, now
            others = max(others, echo.others_for())
            clear = echo.clear_for()
            clean = min(held, held - TAIL_S if clear is None else clear)
            if clean >= 0.15:
                audio = self._soft()
                # Its own voice only dies away in the room by now. Someone who talks does not.
                newest, before = (
                    _loudness(audio[-int(b * RATE) : len(audio) - int(a * RATE)]) for a, b in _PAIR
                )
                talking = echo.suspicion() >= 1.0 and newest > max(before - 8.0, _FAINT_DB)
                lively += step if talking else 0.0
                log.debug(
                    "held %.2f clean %.2f level %.0f before %.0f lively %.2f",
                    held,
                    clean,
                    newest,
                    before,
                    lively,
                )
                if lively >= SPEAKING_S and talking:
                    tail = audio[-int(min(clean, 4.0) * RATE) :]
                    spoken = await asyncio.to_thread(voice_s, tail)
                    who = await self._who_speaking(tail) if spoken >= 0.6 * SPEAKING_S else None
                    if who == "":
                        stranger = True
                        break
                    # Enough to know them, or nobody has been taught to it.
                    if who or (spoken >= 0.6 * SPEAKING_S and (self._profile is None or spoken >= 1.2)):
                        found = onset / RATE, False
                        break
                elif not talking and lively < SPEAKING_S:
                    # An order, over before its own voice had gone? Other words may be its echo, misread.
                    if words is None and clean >= 0.3 and (order or others >= 0.12):
                        words = asyncio.create_task(self._read_twice(audio[onset:]))
                    if clean >= NOBODY_S:
                        if words is not None:
                            (one, sure), (two, sure_2) = await words
                            if any(
                                order_given(heard, said, certain=certain, noticed_s=others)
                                for heard, certain in ((one, sure), (two, sure_2))
                            ):
                                found = onset / RATE, True
                            elif someone_else(one, two, said, certain=min(sure, sure_2), noticed_s=others):
                                found = onset / RATE, False
                        break
            if held > HOLD_MOST_S:
                break
        echo.was_someone(found is not None or stranger)
        if found is None:
            speaker.go_on()
            now = time.monotonic()
            (self._doubt.stranger if stranger else self._doubt.nobody)(now)
            log.info("held for %.1f s: %s", now - began, "not someone it knows" if stranger else "nobody")
        return found

    async def _read(self, audio: np.ndarray) -> list[tuple[str, float, float]]:
        try:
            return await asyncio.to_thread(
                transcribe_words, audio, self._settings.asr_root, self._asr_name, profile=None
            )
        except Exception:
            log.exception("could not read a short cut-in")
            return []

    async def _read_twice(self, audio: np.ndarray) -> list[spotter.Look]:
        """The words, and how certain the recognizer is of them: told which words are likely, and not told. It finds
        a very short order more often when it is not."""
        try:
            return [
                await asyncio.to_thread(
                    read_words, audio, self._settings.asr_root, self._asr_name, profile=None, hints=hints
                )
                for hints in (True, False)
            ]
        except Exception:
            log.exception("could not read a short cut-in")
            return [([], 0.0), ([], 0.0)]

    async def _overheard(self) -> bool:
        """While V.O.I.D. works without a word: whether someone just finished saying something that is for it.

        Orders and changes of mind reach it at any time. Its work is not thrown away for people who talk to each
        other, or for the television.
        """
        audio = self._soft()
        ended = await asyncio.to_thread(last_voice, audio)
        if ended is None:
            if self._talk_began is None:
                self._keep_from(1.0)
                return False
            ended = 0
        if self._talk_began is None:
            self._talk_began = time.monotonic() - 0.2
        if len(audio) - ended < OVERHEARD_PAUSE_S * RATE and len(audio) < 30 * RATE:
            return False  # still talking
        began, self._talk_began = self._talk_began, None
        who = await self._who_speaking(audio)
        text = "" if who == "" else await self._transcribe(audio, settled=False)
        more = began - self._turn_ended < GOES_ON_S and len(text.split()) >= 2 and bool(self._last_turn)
        if not text or not (more or meant_for_void(text, known=bool(who))):
            log.info("heard %d words while working, not meant for it", len(text.split()))
            self._keep_from(0.0)
            return False
        # "And for shoes" belongs to what was asked a moment ago. "No, stop" and "actually" replace it.
        self._goes_on_from = self._last_turn if more and not meant_for_void(text, known=False) else ""
        return True

    async def _look(
        self, audio: np.ndarray, *, in_grace: bool, spotted: bool, playing_for: float
    ) -> tuple[bool, float | None, bool | None, tuple[float, bool] | None]:
        """Whose voice the last moments sound like: speech at all, how much like someone allowed, whether its own,
        and an order, when no quicker listener is there to hear it."""
        recent = audio[-int(WHO_WINDOW_S * RATE) :]
        owner = None if self._profile is None else self._profile.owner
        voice = await asyncio.to_thread(voice_in, audio[-RATE // 2 :])
        self_hit = await asyncio.to_thread(self._own.is_self, recent, owner=owner)
        margin = await asyncio.to_thread(self._profile.margin, recent) if self._profile and voice else None
        # Grow VOID's live signature from confirmed echo only — never during grace (owner STOP).
        if (
            voice
            and playing_for - self._own_at >= OWN_MAP_EVERY_S
            and not in_grace
            and not self._echo.owner_talking()
            and ((margin is not None and margin <= TalkingOver.NOT_OWNER) or self_hit is True)
        ):
            self._own_at = playing_for
            await asyncio.to_thread(self._own.note_echo, recent)
        order = None
        if not spotted and voice and not in_grace:
            hit = interruption(await self._read(recent), self._speaker.said_since(WHO_WINDOW_S + ECHO_S))
            order = hit if hit is not None and hit[1] else None
        return voice, margin, self_hit, order

    async def _watch(self) -> None:
        """Always listening during a reply, whether V.O.I.D. is talking or working.

        Three ways to be heard over its own voice, the quickest first: someone talks, so it holds its breath and
        makes sure (`_hold_and_listen`); the voice is one it knows; or an order such as "stop" is among the words.
        The volume never changes: lowering it on a hunch made the voice go up and down (docs/PROGRESS.md, H14).
        """
        settings = self._settings
        idle = last_look = last_spot = speak_started = doubtful_until = 0.0
        talking_over = TalkingOver()
        was_playing = False
        look: asyncio.Task[Any] | None = None
        spot: Future[spotter.Look] | None = None
        ordered = Ordered()
        spot_said = ""
        self._talk_began, self._turn_ended, self._own_at = None, time.monotonic(), 0.0
        use_spotter = spotter.on_gpu() or spotter.available(settings.asr_root)
        if use_spotter and not spotter.on_gpu():
            spotter.warm_up(settings.asr_root)
        try:
            while True:
                await asyncio.sleep(WATCH_EVERY_S)
                now = time.monotonic()
                playing = self._speaker.speaking
                if playing and not was_playing:
                    speak_started, self._own_at = now, 0.0
                    talking_over.reset()
                    ordered = Ordered()
                    self._doubt.new_reply()
                was_playing = playing
                idle = 0.0 if (self._replying or playing) else idle + WATCH_EVERY_S
                if idle > ABANDONED_S:
                    await self.cancel()
                    return
                clear = self._echo.clear_for()
                silent = self._speaker.silent_for if not playing else 0.0 if clear is None else clear
                if (self._replying or playing) and silent > WORKING_S:
                    try:
                        if await self._overheard():
                            await self._interrupted(0.0, order=False, why="said while it worked")
                            return
                    except Exception:
                        log.exception("could not listen while working")
                        self._keep_from(0.0)
                    continue
                self._talk_began = None
                self._keep_last(WATCH_WINDOW_S)
                audio = self._soft()
                if not playing or len(audio) < RATE // 2:
                    continue
                in_grace = now - speak_started < SPEECH_GRACE_S
                found: tuple[float, bool] | None = None
                why = "voiceprint"
                try:
                    if not in_grace and self._doubt.someone(self._echo.suspicion(), now):
                        found = await self._hold_and_listen()
                        why = "someone talking"
                        if found is None:
                            talking_over.reset()
                            continue
                    # The stop-word listener: collect its answer, then start the next look straight away.
                    if spot is not None and spot.done():
                        heard, certain = spot.result() if spot.exception() is None else ([], 0.0)
                        spot = None
                        hit = interruption(heard, spot_said) if heard else None
                        is_order = hit is not None and hit[1]
                        given = ordered.look(is_order, certain, self._echo.others_for(), now)
                        if found is None and hit is not None and given:
                            # It read what was heard when it was asked, a moment ago.
                            ago = now - last_spot + spotter.WINDOW_S - hit[0]
                            found = max(0.0, len(audio) / RATE - ago - 0.1), True
                            log.info("heard an order to stop: %s", " ".join(w for w, *_ in heard)[:80])
                    if use_spotter and spot is None and found is None and now - last_spot >= SPOT_EVERY_S:
                        last_spot = now
                        spot_said = self._speaker.said_since(spotter.WINDOW_S + ECHO_S)
                        spot = spotter.listen(settings.asr_root, audio)
                    # Whose voice it is takes longer to tell, so that runs beside this.
                    if look is not None and look.done():
                        voice, margin, self_hit, order = look.result()
                        look = None
                        elapsed, last_look = now - last_look, now
                        if in_grace or self._profile is None:
                            talking_over.reset()
                        elif voice and talking_over.look(margin, self_hit, elapsed) and found is None:
                            # They began to speak before they were first noticed.
                            ago = max(WHO_WINDOW_S, talking_over.noticed_s + 1.0)
                            found = max(0.0, len(audio) / RATE - ago), False
                        found = found or order
                    if look is None and found is None:
                        look = asyncio.create_task(
                            self._look(
                                audio, in_grace=in_grace, spotted=use_spotter, playing_for=now - speak_started
                            )
                        )
                except Exception:
                    log.exception("could not listen for an interruption")
                    look = spot = None
                    continue
                if found is None:
                    continue
                if why != "someone talking" and self._echo.knows_room() and self._echo.others_for() < 0.3:
                    # Words and voices can be imagined in what is left of an echo, so make sure first.
                    if now < doubtful_until:
                        continue
                    found = await self._hold_and_listen(order=found[1])
                    talking_over.reset()
                    if found is None:
                        doubtful_until = now + 4.0
                        continue
                start, order_ = found
                # Ghost barge while research is still silent (no TTS yet) — keep looking up; do not cancel.
                if not order_ and not self._speaker.utterance_text() and not self._speaker.aloud(30):
                    log.info("ignored barge during silent research")
                    talking_over.reset()
                    continue
                await self._interrupted(start, order=order_, why="an order" if order_ else why)
                return
        finally:
            if look is not None:
                look.cancel()
            if spot is not None:
                spot.cancel()

    def _keep_last(self, seconds: float) -> None:
        self._recorder.drop_before(max(0, len(self._recorder.snapshot()) - int(seconds * RATE)))

    async def _interrupted(self, start: float, *, order: bool, why: str) -> None:
        """End the reply and everything it was doing. What was said, from `start` on, opens the next turn: "stop the
        recording" is more than a stop."""
        self._cut_after = self._echo.others_since()
        await asyncio.to_thread(self._speaker.stop)
        self._recorder.drop_before(max(0, int(start * RATE)))
        self._keep_soft()
        self._carried, self._ordered = True, order
        self._interrupting, self._watcher = self._watcher, None
        self._replying = False
        log.info("interrupted: %s", why)
        if report := self._echo.report():
            log.info("%s", report)
        if self._trial is not None:
            self._trial.set()
            return
        await self._write(EventType.VOICE_STATE_CHANGED, {"state": "idle", "interrupted": True})
        if self.on_interrupt is not None:
            await self.on_interrupt()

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

    async def _transcribe(self, audio: Any, *, settled: bool = True) -> str:
        """Recognize the owner only: echo-cleaned audio, owner voice filter, then phrase repair once it is `settled`
        that they have finished."""
        settings = self._settings
        text = await asyncio.to_thread(
            transcribe_samples,
            audio,
            RATE,
            settings.asr_root,
            self._asr_name,
            profile=self._profile,
        )
        return self._settle(text) if settled else text

    def _settle(self, text: str) -> str:
        """Repair what was misheard, and learn from "I said X, not Y"."""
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

    async def _passage(self) -> tuple[np.ndarray, float] | None:
        """Someone reads the passage aloud. None when cancelled."""
        self._check = None
        cancel = await self._open_for_setup(keep_raw=True)
        try:
            audio, spoken = await self._read_aloud(
                cancel,
                enough_s=LEARN_SPEECH_S,
                least_s=LEARN_MIN_S,
                quiet_s=LEARN_QUIET_S,
                limit_s=LEARN_LIMIT_S,
            )
            raw = self._recorder.raw()
        finally:
            self._turn = None
            await self._discard_recording()
        if cancel.is_set():
            return None
        fine, advice = await asyncio.to_thread(microphone_advice, raw)
        self._check = (fine, f"Heard {spoken:.0f} seconds of speech. {advice}")
        return audio, spoken

    async def learn_owner(self) -> bool:
        """Setup, step one: the owner reads the passage. The sound stays in memory until V.O.I.D. has heard itself.
        False when cancelled."""
        found = await self._passage()
        if found is None:
            return False
        self._learned, self._learned_orders = found[0], None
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
        self._learned_orders = audio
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

    def _voice_as_made(self) -> np.ndarray:
        """V.O.I.D.'s own voice without a room around it. Known on every PC, however its speaker sounds."""
        try:
            samples, rate = synthesize(SAMPLE[:600], self._settings.tts_root, self._settings.tts_voice)
            return to_reference(samples, rate)
        except Exception:
            log.info("setup: no natural voice to compare with", exc_info=True)
            return np.zeros(0, dtype=np.float32)

    async def learn_own(self) -> bool:
        """Setup, step three: V.O.I.D. talks and hears itself, and learns how its voice comes back in this room."""
        if self._learned is None:
            raise VoiceError("read the sentences aloud first")
        cancel = await self._open_for_setup(keep_raw=True)
        try:
            await asyncio.to_thread(self._speaker.start, SAMPLE)
            while not cancel.is_set() and self._speaker.busy:  # noqa: ASYNC110
                await asyncio.sleep(0.1)
            await asyncio.sleep(TAIL_S)
            clean, raw = self._soft(), self._recorder.raw()
            levels = self._echo.levels() or self._echo.last_levels
        finally:
            self._turn = None
            await self._discard_recording()
        if cancel.is_set():
            return False
        owner, orders = self._learned, self._learned_orders
        made = await asyncio.to_thread(self._voice_as_made)
        try:
            profile = await asyncio.to_thread(
                learn, owner, [made, raw, clean], self._speaker_model, orders=orders
            )
        except VoicesTooAlike as e:
            raise VoiceError(str(e)) from e
        self._learned = self._learned_orders = None
        heard = -100.0 if levels is None else levels[0]
        if levels is not None:
            log.info("setup: microphone %.0f dB while speaking, %.0f dB after echo removal", *levels)
        self._check = (
            heard <= LOUD_ECHO_DB,
            "My voice is loud at your microphone. I still hear you over it, but best with the speaker a little "
            "quieter or further from the microphone."
            if heard > LOUD_ECHO_DB
            else "I know my own voice in this room now, and it is quiet enough to hear you over it.",
        )
        # The others it knows stay: only the owner was taught again.
        if self._profile is not None:
            others = {n: p for n, p in self._profile.allowed.items() if n != "owner"}
            lately = {n: p for n, p in self._profile.lately.items() if n != "owner"}
            profile = replace(profile, allowed={**profile.allowed, **others}, lately=lately)
        await self._keep_profile(profile)
        self._own = OwnMap(self._speaker_model)
        self._own.seed(profile.own_voice)
        log.info(
            "setup: voices apart by %.2f; owner note %.0f Hz / %.0f dB; own note %.0f Hz / %.0f dB",
            profile.gap,
            profile.owner_pitch_hz,
            profile.owner_level_db,
            profile.own_pitch_hz,
            profile.own_level_db,
        )
        return True

    async def _keep_profile(self, profile: VoiceProfile) -> None:
        await asyncio.to_thread(profile.save, self._settings.voice_profile_path)
        self._profile = profile

    async def stop_test(self) -> bool:
        """Setup, last step: V.O.I.D. talks and the owner talks over it, with any words. The same listener as in a
        conversation; the result says how fast it stopped, what it understood, and whether it knew who it was. False
        when cancelled."""
        self.preload()
        if self._asr_loader is not None:
            await asyncio.to_thread(wait, [self._asr_loader], 60)
        cancel = await self._open_for_setup()
        self._echo.levels()
        trial = self._trial = asyncio.Event()
        text, who = "", None
        try:
            await asyncio.to_thread(self._speaker.start, STOP_TEST)
            self._watcher = asyncio.create_task(self._watch(), name="voice-watch")
            while not cancel.is_set() and self._speaker.busy and not trial.is_set():  # noqa: ASYNC110
                await asyncio.sleep(WATCH_EVERY_S)
            if trial.is_set() and not cancel.is_set():
                self._was_carried, self._carried, self._said = True, False, self._speaker.utterance_text()
                self.last_speaker = None
                _heard, text = await self._hear(cancel, no_speech_s=2.0, limit_s=12.0)
                who = self.last_speaker
        finally:
            self._trial = self._turn = None
            await self._end_watch()
            await asyncio.to_thread(self._speaker.stop)
            await self._discard_recording()
        if cancel.is_set():
            return False
        levels = self._echo.levels() or self._echo.last_levels
        loud = levels is not None and levels[0] > LOUD_ECHO_DB
        if trial.is_set():
            knew = " And I knew it was you." if who == "owner" else ""
            self._check = (
                True,
                f"I stopped {max(0.2, self._cut_after):.1f} seconds after you began"
                + (f", and understood: \u201c{text}\u201d." if text else ".")
                + knew,
            )
        else:
            self._check = (
                False,
                "I did not hear anyone over my own voice. "
                + (
                    "I am very loud at your microphone: turn the speaker down or use headphones, and try again."
                    if loud
                    else "Try once more, a little closer to the microphone."
                ),
            )
        log.info("setup: talking over it %s", "worked" if trial.is_set() else "was not noticed")
        return True

    async def who_is_it(self) -> bool:
        """Someone says a sentence, and V.O.I.D. says who it was. False when cancelled."""
        if self._profile is None:
            raise VoiceError("teach V.O.I.D. your voice first")
        self._check = None
        cancel = await self._open_for_setup()
        try:
            audio, _spoken = await self._read_aloud(
                cancel, enough_s=2.5, least_s=1.0, quiet_s=0.8, limit_s=20.0
            )
        finally:
            self._turn = None
            await self._discard_recording()
        if cancel.is_set():
            return False
        heard = await asyncio.to_thread(self._profile.recognise, audio)
        name = "" if heard is None else "you" if heard.name == "owner" else heard.name
        if heard is None:
            self._check = (False, "That was too short to tell. Say a whole sentence.")
        elif heard.sure:
            self._check = (True, f"That is {name}.")
        elif heard.someone_else:
            self._check = (True, "That is nobody I know. I would not listen to this voice.")
        else:
            self._check = (
                False,
                f"I think that is {name}, but I am not certain. I would listen all the same. Teaching me the voice "
                "again in this spot makes it surer.",
            )
        return True

    async def forget_owner(self) -> None:
        self._profile = self._learned = None
        self._own = OwnMap(self._speaker_model)
        await asyncio.to_thread(self._settings.voice_profile_path.unlink, missing_ok=True)

    async def learn_person(self, name: str) -> bool:
        """Add another person it knows. They read the same passage the owner did. False when cancelled."""
        if self._profile is None:
            raise VoiceError("teach V.O.I.D. your voice first")
        found = await self._passage()
        if found is None:
            return False
        try:
            profile = await asyncio.to_thread(self._profile.with_person, name, found[0])
        except VoicesTooAlike as e:
            raise VoiceError(str(e)) from e
        await self._keep_profile(profile)
        log.info("added a voice; %d are known", len(profile.allowed))
        return True

    async def forget_person(self, name: str) -> None:
        if self._profile is None:
            raise VoiceError("no voices are known yet")
        try:
            profile = self._profile.without_person(name)
        except VoicesTooAlike as e:
            raise VoiceError(str(e)) from e
        await self._keep_profile(profile)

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
        await asyncio.to_thread(self._speaker.release)
        await asyncio.to_thread(self._recorder.stop)
        self._listening = False
        if self._asr_loader is not None:
            # Leaving while the GPU is loading the model would crash.
            await asyncio.to_thread(wait, [self._asr_loader], 60)
