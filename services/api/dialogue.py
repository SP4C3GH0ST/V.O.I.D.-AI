"""What V.O.I.D. answers in a conversation without asking a model: at once, the same in chat and by voice.

- "schedule a task" starts the New Task questions, one at a time, and makes the task from the answers.
- "that will be all" ends the exchange with a short word.
- "search Adobe in the Microsoft Store", with that app open, uses the open window. The same for a site that is already
  open in Chrome. Only who wants to be asked each time is asked.

The state between a question and its answer is stored with V.O.I.D.'s own message in the event log, so the owner can
start by voice, go on in chat, and lose nothing at a restart.
"""

from __future__ import annotations

import asyncio
import logging
import math
import re
import time
from collections.abc import Callable
from typing import Any, Protocol
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from services.api import tasks
from services.api.events import EventWriter
from services.api.project_service import ProjectRunRejected, ProjectService
from services.api.runs import Said
from void.persistence import project_repo, repo
from void.personal import habits, profile
from void.projects import interview
from void.projects.dag import ProjectPlanError
from void.runtime import app_search, orders, site_intent
from void.runtime.app_search import HERE, NEW, AppSearch
from void.runtime.base import Completed
from void.runtime.greeting import closing, farewell

log = logging.getLogger("void.dialogue")

WINDOW = "window"
TAB = "tab"
RESULTS = "results"
NOTICE = "notice"
APP_ASKS = "app_asks"
OFFER = "offer"
READ_IT = "Read it"
OPEN_ONE, NEW_ONE, ALWAYS = "Use the open one", "Open a new one", "Always use the open one"
APPS_FRESH_S = 600.0

# At a question with choices, words like these are a new request and not an answer.
_ANOTHER = re.compile(
    r"^\W*(?:(?:hey|ok|okay|so|and|but|wait|actually|void|sir|please)[\s,]+)*(?:what|who|whose|when|where|why|how|which|"
    r"is\s+(?:it|there)|are\s+there|did|does|do\s+you|can\s+you|could\s+you|tell\s+me|show\s+me|open|play|close|"
    r"look\s+up|search|find|turn|mute|unmute|remind|remember|write|read|take\s+a|translate|explain|set\s+the)\b",
    re.IGNORECASE,
)
_RESUME = re.compile(
    r"\b(?:(?:back|return)\s+to|continue|resume|finish|carry\s+on\s+with|go\s+on\s+with)\s+(?:the|that|my|with\s+the)?\s*"
    r"(?:new\s+)?task\b|\bwhere\s+were\s+we\b",
    re.IGNORECASE,
)
_YES = re.compile(r"^\W*(?:yes|yeah|yep|sure|ok|okay|please|go\s+ahead|do\s+(?:it|that|so))\b", re.IGNORECASE)
_ALWAYS = re.compile(r"\balways\b", re.IGNORECASE)
_THERE = re.compile(r"\b(?:there|that\s+(?:one|tab)|this\s+(?:one|tab)|same\s+(?:one|tab))\b", re.IGNORECASE)
_NO = re.compile(r"^\W*(?:no|nope|cancel|never\s*mind|forget\s+it|leave\s+it|don'?t)\b", re.IGNORECASE)
_READ_IT = re.compile(r"^\W*(?:read|what\s+does\s+it\s+say|tell\s+me|go\s+on|show\s+me)\b", re.IGNORECASE)
_ORDINAL = {
    "first": 0, "1st": 0, "top": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "fourth": 3, "4th": 3, "fifth": 4,
    "5th": 4, "last": -1,
}  # fmt: skip
_OPEN_RESULT = re.compile(
    r"^\W*(?:(?:yes|yeah|ok|okay|please|sure|then|and|now|can\s+you|could\s+you)[\s,]+)*"
    r"(?:open|show|select|choose|pick|click|press|go\s+(?:to|with|into)|take)\s+(?:me\s+)?(?:up\s+)?(?:the\s+)?(?P<what>.+?)\W*$",
    re.IGNORECASE,
)


class Notices(Protocol):
    async def about_notice(self, text: str, *, since: float) -> tuple[str, int | None] | None: ...

    async def read_notice(self, notice_id: int) -> str: ...


class Dialogue:
    def __init__(
        self,
        sm: async_sessionmaker[AsyncSession],
        writer: EventWriter,
        projects: ProjectService,
        *,
        actor: str = "owner",
    ) -> None:
        self._sm = sm
        self._writer = writer
        self._projects = projects
        self._actor = actor
        self.timezone = ""
        """The owner's time zone, as the app last told it."""
        self.notices: Notices | None = None
        """Answers about notifications, once there is something that watches them."""
        self._heard_at = -math.inf
        self._apps: dict[str, str] = {}
        self._apps_at = 0.0
        self.installed: Callable[[], dict[str, str]] = _installed
        self.open_titles: Callable[[str], list[str]] = _open_titles
        self.open_tab: Callable[[str], str | None] = _open_tab

    def use_timezone(self, name: str) -> None:
        """An unknown name is ignored: a task must not fail over it."""
        try:
            ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError, OSError):
            return
        self.timezone = name

    async def hear(self, conversation_id: UUID, text: str, *, spoken: bool) -> Said | None:
        """V.O.I.D.'s own answer to this message, or None to leave it to the model."""
        said = text.strip()
        address = profile.address()
        if said and len(said) <= 400:
            profile.learn_address(said)
        async with self._sm() as s:
            last = await repo.last_reply(s, conversation_id)
        state = last.get("dialogue")
        if isinstance(state, dict):
            answered = await self._answer(state, said, address)
            if answered is not None:
                return answered
        if closing(said):
            return _say(farewell(address))
        habits.learn_window(said)
        before, self._heard_at = self._heard_at, time.monotonic()
        if self.notices is not None and (told := await self.notices.about_notice(said, since=before)):
            words, notice = told
            if notice is None:
                return _say(words)
            state = {"kind": NOTICE, "id": notice}
            return Said(reply=Completed(words, extra={"dialogue": state, "options": [READ_IT]}))
        turn = interview.start(said, address)
        if turn is not None:
            return self._ask(turn)
        return await self._which_window(said, address) or await self._which_tab(said, address)

    async def _answer(self, state: dict[str, Any], said: str, address: str) -> Said | None:
        kind = state.get("kind")
        if kind == interview.KIND:
            return await self._answer_task(state, said, address)
        if kind == WINDOW:
            return self._answer_window(state, said, address)
        if kind == TAB:
            return self._answer_tab(state, said, address)
        if kind == RESULTS:
            return self._answer_results(state, said)
        if kind == APP_ASKS:
            return self._answer_app(state, said, address)
        if kind == OFFER:
            if _NO.match(said):
                return _say(f"Very good{f', {address}' if address else ''}.")
            if not _YES.match(said):
                return None
            return Said(ask=str(state.get("ask") or ""), make=state.get("make"))
        if kind == NOTICE and self.notices is not None:
            if _NO.match(said):
                return _say(f"Very good{f', {address}' if address else ''}.")
            if _YES.match(said) or _READ_IT.match(said):
                return _say(await self.notices.read_notice(int(state.get("id") or 0)))
        return None

    # A new task

    async def _answer_task(self, state: dict[str, Any], said: str, address: str) -> Said | None:
        if state.get("paused"):
            if not _RESUME.search(said):
                return None
            draft = interview.Draft.from_dict(dict(state.get("draft") or {}))
            return self._ask(interview.resume(draft, str(state.get("step") or "topic"), address))
        turn = interview.answer(state, said, address)
        missed = bool(turn.state and turn.state.get("misses"))
        # A topic may well be a question, a name is not.
        aside = state.get("step") == "name" and said.endswith("?") and turn.create is None
        if turn.leave or aside or (missed and _ANOTHER.match(said)):
            # They moved on. The model answers this one, and "back to the task" picks the questions up again.
            kept = {k: v for k, v in state.items() if k != "misses"} | {"paused": True}
            return Said(keep={"dialogue": kept})
        if turn.create is not None:
            return await self._make(turn.create, turn.run, address)
        return self._ask(turn)

    def _ask(self, turn: interview.Turn) -> Said:
        extra: dict[str, Any] = {}
        if turn.state is not None:
            extra = {"dialogue": turn.state, "options": list(turn.options)}
        return Said(reply=Completed(turn.say, extra=extra))

    async def _make(self, draft: interview.Draft, run: bool, address: str) -> Said:
        sir = f", {address}" if address else ""
        try:
            built = tasks.build_plan(
                draft.topic or "",
                guidelines=draft.guidelines or "",
                name=draft.name or "",
                online=draft.online is not False,
                depth=draft.depth or "medium",
                saves=draft.saves,
            )
            plan = await tasks.create(self._writer, actor=self._actor, plan=built)
            plan, scheduled = await tasks.activate_and_schedule(
                self._writer,
                actor=self._actor,
                plan=plan,
                timezone=await self._zone(),
                days=draft.days or [],
                hour=draft.hour or 0,
                minute=draft.minute,
            )
        except ProjectPlanError as e:
            return _say(f"I could not make that task{sir}: {e}.")
        bits = []
        shown: dict[str, Any] = {"project_id": str(plan.id), "name": plan.name}
        if run:
            try:
                started = await self._projects.start_run(principal_id=self._actor, plan=plan, approved=True)
            except ProjectRunRejected as e:
                bits.append(f"\u201c{plan.name}\u201d is ready{sir}, but it did not start: {e}.")
            else:
                shown["run_id"] = str(started.id)
                bits.append(f"\u201c{plan.name}\u201d is running now{sir}. I will save it when it is done.")
        else:
            bits.append(f"\u201c{plan.name}\u201d is active{sir}.")
        if scheduled:
            first = min(scheduled, key=lambda item: item.next_run_at)
            at = first.next_run_at.astimezone(ZoneInfo(first.timezone))
            again = "It then runs" if run else "It runs"
            bits.append(
                f"{again} {interview.days_text(draft.days or [])} at {at:%H:%M}, next on {at:%A} {at.day} {at:%B}."
            )
        elif not run:
            bits.append("Say run it, or press Run on the Tasks page, whenever you want it.")
        return Said(reply=Completed(" ".join(bits), extra={"task": shown}))

    async def _zone(self) -> str:
        if self.timezone:
            return self.timezone
        async with self._sm() as s:
            known = await project_repo.list_schedules(s, principal_id=self._actor)
        return known[0].timezone if known else "UTC"

    # Which window

    async def _which_window(self, said: str, address: str) -> Said | None:
        if not re.search(r"\b(search|look|find|check|hunt)\b", said, re.IGNORECASE) or len(said) > 400:
            return None
        found = app_search.requested_app_search(said, _maybe)
        if found is None:
            return None
        try:
            names = await self._installed_apps()
            found = app_search.requested_app_search(said, lambda name: resolve_app(name, names))
            if found is None or found.place is not None:
                return None
            if not await asyncio.to_thread(self.open_titles, found.app):
                return None
        except Exception:
            log.info("could not look at the open windows", exc_info=True)
            return None
        settled = habits.preferred_window(found.app) or HERE
        if settled in (HERE, NEW):
            return Said(ask=app_search.as_request(found, settled))
        sir = f", {address}" if address else ""
        state = {
            "kind": WINDOW,
            "app": found.app,
            "queries": list(found.queries),
            "then": found.then,
        }
        ask = f"{found.app} is already open{sir}. Shall I search there, or open a new one?"
        return Said(reply=Completed(ask, extra={"dialogue": state, "options": [OPEN_ONE, NEW_ONE, ALWAYS]}))

    async def _which_tab(self, said: str, address: str) -> Said | None:
        found = site_intent.tab_question(said)
        if found is None or not await asyncio.to_thread(self.open_tab, found.site):
            return None
        settled = habits.preferred_window(found.site) or HERE
        if settled in (HERE, NEW):
            return Said(ask=_in_tab(said, settled))
        name = _site_name(found.site)
        sir = f", {address}" if address else ""
        ask = f"{name} is already open in Chrome{sir}. Shall I use that tab, or a new one?"
        state = {"kind": TAB, "site": found.site, "said": said}
        return Said(reply=Completed(ask, extra={"dialogue": state, "options": [OPEN_ONE, NEW_ONE, ALWAYS]}))

    def _answer_tab(self, state: dict[str, Any], said: str, address: str) -> Said | None:
        place = _place(said)
        if place is None:
            return _say(f"Very good{f', {address}' if address else ''}.") if _NO.match(said) else None
        habits.note_window(str(state.get("site") or ""), place, always=_ALWAYS.search(said) is not None)
        return Said(ask=_in_tab(str(state.get("said") or ""), place))

    def _answer_window(self, state: dict[str, Any], said: str, address: str) -> Said | None:
        place = _place(said)
        if place is None:
            return _say(f"Very good{f', {address}' if address else ''}.") if _NO.match(said) else None
        app = str(state.get("app") or "")
        habits.note_window(app, place, always=_ALWAYS.search(said) is not None)
        found = AppSearch(
            app, tuple(str(q) for q in state.get("queries") or ()), place, str(state.get("then") or "")
        )
        return Said(ask=app_search.as_request(found, place))

    # A question of an app that is in the way of an order

    def _answer_app(self, state: dict[str, Any], said: str, address: str) -> Said | None:
        choices = [str(c) for c in state.get("choices") or []]
        words = re.sub(r"[^a-z0-9 ]+", "", said.casefold()).strip()
        picked = next((c for c in choices if c.casefold() == words), None) or next(
            (
                c
                for c in choices
                if re.search(rf"\b{re.escape(re.sub(r'[^a-z0-9 ]+', '', c.casefold()))}\b", words)
            ),
            None,
        )
        if picked is None:
            ordinal = next(
                (at for word, at in _ORDINAL.items() if re.fullmatch(rf"(?:the )?{word}(?: one)?", words)),
                None,
            )
            picked = choices[ordinal] if ordinal is not None and ordinal < len(choices) else None
        if picked is None:
            return _say(f"Very good{f', {address}' if address else ''}.") if _NO.match(said) else None
        return Said(ask=orders.answered(str(state.get("app") or ""), picked, str(state.get("act") or "")))

    # "Open the first one"

    def _answer_results(self, state: dict[str, Any], said: str) -> Said | None:
        names = [str(n) for n in state.get("results") or []]
        match = _OPEN_RESULT.match(said)
        if not names or (match is None and not _YES.match(said)):
            return None
        picked = names[0]
        if match is not None:
            what = match.group("what").casefold()
            ordinal = next((at for word, at in _ORDINAL.items() if re.search(rf"\b{word}\b", what)), None)
            if ordinal is not None and ordinal < len(names):
                picked = names[ordinal]
            elif re.fullmatch(r"(?:it|that|this|that\s+one|this\s+one|one)", what):
                picked = names[0]
            else:
                named = [n for n in names if what in n.casefold()]
                if not named:
                    return None
                picked = named[0]
        return Said(ask=app_search.open_request(str(state.get("app") or ""), picked))

    async def _installed_apps(self) -> dict[str, str]:
        if not self._apps or time.monotonic() - self._apps_at > APPS_FRESH_S:
            self._apps = await asyncio.to_thread(self.installed)
            self._apps_at = time.monotonic()
        return self._apps


def _say(text: str) -> Said:
    return Said(reply=Completed(text))


def _place(said: str) -> str | None:
    """HERE or NEW from an answer such as "the open one", "yes, there" or "a new tab"."""
    place = app_search.place_of(said)
    if place is None and site_intent.wants_new_tab(said):
        return NEW
    if place is None and (_YES.match(said) or _THERE.search(said)):
        return HERE
    return place


def _in_tab(said: str, place: str) -> str:
    """The request in full once the tab is settled. The open tab is what a search uses by itself."""
    return f"{said.rstrip(' .!?')}, in a new tab" if place == NEW else said


def _site_name(site: str) -> str:
    known = {
        "youtube.com": "YouTube",
        "hotstar.com": "JioHotstar",
        "primevideo.com": "Prime Video",
        "imdb.com": "IMDb",
    }
    return known.get(site) or site.removeprefix("www.").split(".")[0].capitalize()


def _maybe(name: str) -> str | None:
    """Any name will do for the cheap first look, before the PC is asked what is installed."""
    return name


def resolve_app(name: str, installed: dict[str, str]) -> str | None:
    from void.control import apps

    try:
        return apps.match(name, list(installed))
    except apps.CannotOpen:
        return None


def _installed() -> dict[str, str]:
    from void.control import apps

    return apps.known()


def _open_titles(app: str) -> list[str]:
    from void.control import app_search as driver

    return driver.open_titles(app)


def _open_tab(site: str) -> str | None:
    from void.control import browser

    return browser.open_tab_title(site)
