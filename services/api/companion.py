"""What V.O.I.D. does unasked: steps aside when the GPU is needed, and says that a notification came in.

Low power: while a game or an editor uses the GPU, the large models leave it, qwen3:8b answers when spoken to and
leaves again, and speech recognition moves to the processor.

Notifications: only the app is named. Who it is from and what it says is read only after the owner agrees.
"""

from __future__ import annotations

import asyncio
import logging
import math
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from services.api.events import EventWriter
from services.api.voice_service import VoiceError, VoiceService
from void.control import activity, notices
from void.domain.models import AuditRecord, Event, EventType, PolicyDecisionKind
from void.persistence import repo
from void.personal.profile import address
from void.runtime.assistant import AssistantRuntime
from void.runtime.base import AgentRuntime
from void.runtime.notice_intent import notice_request
from void.settings import Settings

log = logging.getLogger("void.companion")

ACTOR = "companion"
POWER_EVERY_S = 2.0
# Starting the desktop and loading the model spikes the GPU; ignore that for a while.
POWER_GRACE_S = 90.0
NOTICES_EVERY_S = 2.0
# After speaking about an app, more from the same app waits this long and is then mentioned together.
SAME_APP_S = 45.0
# Held while a conversation is open, then spoken when it ends — keep them long enough for that.
SPEAK_WITHIN_S = 1_800.0
KEEP = 80
# This many are read when all of them are asked for.
SEVERAL = 5

_YES = re.compile(
    r"\b(yes|yeah|yep|yup|yea|aye|sure|ok|okay|alright|please|go ahead|go on|go for it|do it|do so|do that|check|read|"
    r"tell me|who|whom|from|what|say|says|hear it|show me|open it|of course|absolutely|definitely|certainly|"
    r"mhm|uh[- ]?huh|by all means|fire away)\b",
    re.IGNORECASE,
)
_NO = re.compile(
    r"\b(no|nope|nah|not now|later|don't|do not|ignore|leave it|skip|never mind)\b", re.IGNORECASE
)


# "Yes, read it" and "what does it say" want all of it, not only the name.
_ALL = re.compile(r"\b(read|what|say|says|hear it|all of it|everything)\b", re.IGNORECASE)
# How long "who is it from?" still means the notification it told about.
TOLD_S = 600.0


def agreed(answer: str | None) -> bool:
    """Only a clear yes. Anything doubtful keeps the notification private."""
    return bool(answer and _YES.search(answer) and not _NO.search(answer))


def announcement(app: str, count: int, message: bool) -> str:
    name = address()

    def said(line: str) -> str:
        return f"{name[0].upper()}{name[1:]}, {line}" if name else line[0].upper() + line[1:]

    if message:
        what = f"a message on {app}" if count == 1 else f"{count} new messages on {app}"
        return said(
            f"you have {what}. Shall I tell you who {'it is' if count == 1 else 'the last one is'} from?"
        )
    what = f"a notification from {app}" if count == 1 else f"{count} notifications from {app}"
    return said(
        f"there {'is' if count == 1 else 'are'} {what}. "
        f"Shall I read {'it' if count == 1 else 'the last one'}?"
    )


def _ended(text: str) -> str:
    said = text.strip()
    return said if said.endswith((".", "!", "?", "\u2026")) else f"{said}."


def _words(found: notices.NoticeText) -> str:
    return " ".join(_ended(part) for part in (found.title, found.text) if part.strip()) or "It has no text."


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    power: Literal["auto", "low", "full"] = "auto"
    announce: bool = True
    """Say aloud that a notification came in, and from which app."""
    listen_for_answer: bool = True
    """Open the microphone for a few seconds after asking about one."""
    learn: bool = True
    """Pick up lasting facts and preferences from conversations by itself."""


class NoticeOut(BaseModel):
    id: int
    app: str
    message: bool
    at: float


class CompanionOut(BaseModel):
    preferences: Preferences
    low_power: bool
    because: str | None
    """The app that needs the GPU, when low power was chosen automatically."""
    low_power_model: str
    notice_access: str
    notices: list[NoticeOut]


class Companion:
    def __init__(
        self,
        writer: EventWriter,
        settings: Settings,
        voice: VoiceService,
        runtime: AgentRuntime,
        active_work: Callable[[], int],
    ) -> None:
        self._writer = writer
        self._settings = settings
        self._voice = voice
        self._runtime = runtime
        self._active_work = active_work
        self._path: Path = settings.data_dir / "companion.json"
        self.preferences = self._load()
        self.low_power = False
        self._watch = activity.LoadWatch()
        self._access = "not checked"
        self._notices: dict[int, notices.Notice] = {}
        self._seen: set[int] | None = None
        self._cleared: set[int] = set()
        self._waiting: dict[str, list[notices.Notice]] = {}
        self._spoken_at: dict[str, float] = {}
        self._tasks: list[asyncio.Task[None]] = []
        self._asking: asyncio.Task[None] | None = None
        self._told: tuple[notices.Notice, float] | None = None
        self._started_at = time.monotonic()

    def _load(self) -> Preferences:
        try:
            return Preferences.model_validate_json(self._path.read_text(encoding="utf-8"))
        except (OSError, ValidationError):
            return Preferences()

    def start(self) -> None:
        self._tasks = [
            asyncio.create_task(self._power_loop(), name="companion-power"),
            asyncio.create_task(self._notice_loop(), name="companion-notices"),
        ]

    async def shutdown(self) -> None:
        tasks = [*self._tasks, *([self._asking] if self._asking else [])]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def status(self) -> CompanionOut:
        automatic = self.preferences.power == "auto"
        shown = [
            NoticeOut(id=n.id, app=n.app, message=n.message, at=n.at.timestamp())
            for n in sorted(self._notices.values(), key=lambda n: -n.id)
            if n.id not in self._cleared
        ]
        return CompanionOut(
            preferences=self.preferences,
            low_power=self.low_power,
            because=(self._watch.app or "a full-screen app") if self.low_power and automatic else None,
            low_power_model=self._settings.low_power_model,
            notice_access=self._access,
            notices=shown[:KEEP],
        )

    async def change(self, preferences: Preferences) -> CompanionOut:
        self.preferences = preferences
        text = preferences.model_dump_json(indent=2)

        def save() -> None:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(text, encoding="utf-8")

        await asyncio.to_thread(save)
        await self._apply_power()
        return self.status()

    def model_for(self, wanted: str, spoken: bool) -> str:
        """The model for one message. Speech always uses a model that is already loaded: a pause is worse there."""
        if self.low_power:
            return self._settings.low_power_model
        return self._settings.default_model if spoken else wanted

    # Power

    async def _power_loop(self) -> None:
        meter = await asyncio.to_thread(activity.GpuMeter)
        try:
            while True:
                await asyncio.sleep(POWER_EVERY_S)
                try:
                    app, percent = await asyncio.to_thread(lambda: activity.others(meter.read(), meter.held))
                    game = activity.shell_state() == activity.FULL_SCREEN_GAME
                    self._watch.update(app, percent, game, time.monotonic())
                    await self._apply_power()
                except Exception:
                    log.exception("could not check what the PC is busy with")
        finally:
            meter.close()

    async def _apply_power(self) -> None:
        automatic = self.preferences.power == "auto" and self._watch.busy
        if automatic and time.monotonic() - self._started_at < POWER_GRACE_S:
            automatic = False
        wanted = self.preferences.power == "low" or automatic
        # A reply that is being written is finished first.
        if wanted == self.low_power or self._active_work():
            return
        self.low_power = wanted
        because = self._watch.app if self.preferences.power == "auto" else None
        log.info("low power %s%s", "on" if wanted else "off", f" ({because})" if because else "")
        await self._voice.set_low_power(wanted)
        if isinstance(self._runtime, AssistantRuntime):
            await self._runtime.set_low_power(wanted, self.model_for(self._settings.default_model, False))
        await self._event(EventType.SYSTEM_POWER, {"low": wanted, "because": because})

    # Notifications

    async def _notice_loop(self) -> None:
        self._access = await asyncio.to_thread(notices.access)
        while True:
            try:
                if self._access == "allowed":
                    await self._look()
                else:
                    self._access = await asyncio.to_thread(notices.access)
                # Always retry: notices that arrived during a conversation wait until it ends.
                self._speak_next()
            except Exception:
                log.exception("could not look for notifications")
            await asyncio.sleep(NOTICES_EVERY_S)

    async def _look(self) -> None:
        now = await asyncio.to_thread(notices.current)
        self._notices = {n.id: n for n in now}
        self._cleared &= set(self._notices)
        if self._seen is None:
            # What was there before V.O.I.D. started is not news.
            self._seen = set(self._notices)
            return
        fresh = [n for n in now if n.id not in self._seen]
        self._seen = (self._seen & set(self._notices)) | {n.id for n in fresh}
        for n in fresh:
            self._waiting.setdefault(n.app, []).append(n)
        for app in {n.app for n in fresh}:
            count = sum(n.app == app for n in fresh)
            await self._event(EventType.NOTICE_ARRIVED, {"app": app, "count": count})

    def _quiet(self) -> bool:
        """When saying something would interrupt the owner. The notification still shows on screen."""
        return (
            not self.preferences.announce
            or self._voice.engaged
            or activity.locked()
            or activity.shell_state() == activity.PRESENTING
            or activity.in_a_call()
        )

    def _hold(self, waiting: list[notices.Notice]) -> None:
        """Put notices back to wait — conversation was still open, or speech failed."""
        if not waiting:
            return
        app = waiting[-1].app
        held = self._waiting.setdefault(app, [])
        known = {n.id for n in held}
        for n in waiting:
            if n.id not in known and n.id in self._notices:
                held.append(n)
                known.add(n.id)
        # Allow an immediate retry once the conversation frees the mic.
        self._spoken_at.pop(app, None)

    def _speak_next(self) -> None:
        clock = time.monotonic()
        for app in list(self._waiting):
            # Dismissed, or read elsewhere, in the meantime.
            left = [
                n
                for n in self._waiting[app]
                if n.id in self._notices and time.time() - n.at.timestamp() < SPEAK_WITHIN_S
            ]
            if left:
                self._waiting[app] = left
            else:
                del self._waiting[app]
        if not self._waiting or (self._asking and not self._asking.done()) or self._quiet():
            return
        for app, waiting in list(self._waiting.items()):
            if clock - self._spoken_at.get(app, -SAME_APP_S) >= SAME_APP_S:
                del self._waiting[app]
                self._asking = asyncio.create_task(self._tell(waiting), name="companion-tell")
                return

    async def _tell(self, waiting: list[notices.Notice]) -> None:
        last = waiting[-1]
        listen = self.preferences.listen_for_answer
        try:
            # Conversation may have started between queue and now — wait, do not drop.
            if self._quiet():
                self._hold(waiting)
                return
            question = announcement(last.app, len(waiting), last.message)
            self._spoken_at[last.app] = time.monotonic()
            self._told = last, time.monotonic()
            if not listen:
                await self._voice.speak(question.split(". ")[0] + ".")
                return
            answer = await self._ask(question, "Sorry, I did not catch that. Shall I read it to you?")
            self._told = last, time.monotonic()
            if not agreed(answer):
                return
            found = await self.reveal(last.id, "asked aloud")
            if found is None:
                await self._voice.speak("It is no longer there.")
                return
            if not last.message:
                await self._voice.speak(_words(found))
                return
            name = found.title or "someone unnamed"
            if _ALL.search(answer or ""):
                await self._voice.speak(f"It is from {name}. {_ended(found.text or 'It has no text')}")
                return
            if agreed(
                await self._ask(f"It is from {name}. Shall I read it?", "Sorry, shall I read it to you?")
            ):
                await self._voice.speak(found.text or "It has no text.")
        except VoiceError as e:
            log.info("notification not spoken: %s", e)
            self._hold(waiting)
        except Exception:
            log.exception("could not tell about a notification")
            self._hold(waiting)

    async def _ask(self, question: str, again: str) -> str | None:
        """The answer to a question. When something was said that is neither yes nor no, it asks once more."""
        answer = await self._voice.ask(question)
        if answer and not _YES.search(answer) and not _NO.search(answer):
            log.info("the answer about a notification was not understood; asking again")
            answer = await self._voice.ask(again)
        return answer

    async def about_notice(self, text: str, *, since: float = -math.inf) -> tuple[str, int | None] | None:
        """The answer to "who is it from?" and "read my last message", at once and without a model.

        Returns what to say, and the notification that could be read next. None when this is about something else.
        `since`: when the last message in a chat was. "Read it" means the notification only when that came later.
        """
        told = self._told
        fresh = told is not None and time.monotonic() - told[1] < TOLD_S
        # One that came in without a word, while a conversation was open, can be asked about too.
        new = any(time.time() - n.at.timestamp() < TOLD_S for n in self._notices.values())
        wanted = notice_request(text, just_told=fresh)
        if wanted is None and new and notice_request(text, just_told=True) == "who":
            wanted = "who"
        if wanted is None or self._access != "allowed":
            return None
        named = notice_request(text, just_told=False) is not None
        if not named and wanted == "read" and told is not None and told[1] < since:
            return None
        there = sorted((n for n in self._notices.values() if n.id not in self._cleared), key=lambda n: n.id)
        said = text.casefold()
        of_app = [n for n in there if n.app.casefold() in said or n.app.casefold().split()[0] in said.split()]
        picked = of_app or there
        if not of_app and fresh and told is not None and told[0].id in {n.id for n in there}:
            picked = [told[0]]
        elif not of_app and re.search(r"\b(?:messages?|texts?|who)\b", said):
            picked = [n for n in there if n.message] or there
        if not picked:
            return ("There are no notifications waiting.", None) if named else None
        if wanted == "read" and re.search(r"\b(?:notifications|messages|alerts|texts|them|all)\b", said):
            lines = []
            for n in picked[-SEVERAL:]:
                found = await self.reveal(n.id, "asked in the conversation")
                if found is not None:
                    lines.append(f"{found.app}: {_words(found)}")
            left = len(picked) - SEVERAL
            more = f" And {left} older." if left > 0 else ""
            return ("\n".join(lines) + more if lines else "They are no longer there.", None)
        last = picked[-1]
        found = await self.reveal(last.id, "asked in the conversation")
        if found is None:
            return "It is no longer there.", None
        self._told = last, time.monotonic()
        if wanted == "read":
            who = f"From {found.title} on {found.app}: " if last.message and found.title else f"{found.app}: "
            return who + (_ended(found.text) if last.message and found.text else _words(found)), None
        if not last.message:
            return (
                f"It is from {found.app}: {_ended(found.title or 'no title')} Shall I read the rest?",
                last.id,
            )
        return f"It is from {found.title or 'someone unnamed'}, on {found.app}. Shall I read it?", last.id

    async def read_notice(self, notice_id: int) -> str:
        """After "Shall I read it?" was answered with yes."""
        found = await self.reveal(notice_id, "asked in the conversation")
        return (
            "It is no longer there."
            if found is None
            else _ended(found.text or found.title or "It has no text")
        )

    def clear(self) -> CompanionOut:
        """Take every notification off V.O.I.D.'s own list. Windows keeps its own; nothing is deleted there."""
        self._cleared = set(self._notices)
        self._waiting.clear()
        return self.status()

    async def reveal(self, notice_id: int, how: str) -> notices.NoticeText | None:
        """Read one notification because the owner asked to. Recorded in the audit log without its contents."""
        found = await asyncio.to_thread(notices.read, notice_id)

        async def tx(s: AsyncSession) -> tuple[None, list[Event]]:
            record = AuditRecord(
                actor="owner",
                action="notice.read",
                scope=f"notice:{notice_id}",
                policy_decision=PolicyDecisionKind.ALLOW,
                result="ok" if found else "error",
                redacted_summary=f"notification from {found.app} read, {how}"
                if found
                else f"notification already gone, {how}",
            )
            await repo.write_audit(s, record)
            return None, []

        await self._writer.write(tx)
        return found

    async def _event(self, kind: EventType, payload: dict[str, object]) -> None:
        async def tx(s: AsyncSession) -> tuple[None, list[Event]]:
            return None, [await repo.append_event(s, kind, actor=ACTOR, payload=payload)]

        await self._writer.write(tx)
