"""What V.O.I.D. does unasked: steps aside when the GPU is needed, and says that a notification came in.

Low power: while a game or an editor uses the GPU, the large models leave it, qwen3:8b answers when spoken to and
leaves again, and speech recognition moves to the processor.

Notifications: only the app is named. Who it is from and what it says is read only after the owner agrees.
"""

from __future__ import annotations

import asyncio
import logging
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

_YES = re.compile(
    r"\b(yes|yeah|yep|yup|sure|ok|okay|please|go ahead|go on|do it|check|read|tell me|who|of course)\b",
    re.IGNORECASE,
)
_NO = re.compile(
    r"\b(no|nope|nah|not now|later|don't|do not|ignore|leave it|skip|never mind)\b", re.IGNORECASE
)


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


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    power: Literal["auto", "low", "full"] = "auto"
    announce: bool = True
    """Say aloud that a notification came in, and from which app."""
    listen_for_answer: bool = True
    """Open the microphone for a few seconds after asking about one."""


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
        self._waiting: dict[str, list[notices.Notice]] = {}
        self._spoken_at: dict[str, float] = {}
        self._tasks: list[asyncio.Task[None]] = []
        self._asking: asyncio.Task[None] | None = None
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
                    app, percent = await asyncio.to_thread(lambda: activity.others(meter.read()))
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
            if not listen:
                await self._voice.speak(question.split(". ")[0] + ".")
                return
            if not agreed(await self._voice.ask(question)):
                return
            found = await self.reveal(last.id, "asked aloud")
            if found is None:
                await self._voice.speak("It is no longer there.")
            elif not last.message:
                await self._voice.speak(f"{found.title}. {found.text}".strip(". ") + ".")
            elif agreed(
                await self._voice.ask(f"It is from {found.title or 'someone unnamed'}. Shall I read it?")
            ):
                await self._voice.speak(found.text or "It has no text.")
        except VoiceError as e:
            log.info("notification not spoken: %s", e)
            self._hold(waiting)
        except Exception:
            log.exception("could not tell about a notification")
            self._hold(waiting)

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
