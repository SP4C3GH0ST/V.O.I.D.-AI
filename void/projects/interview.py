"""The New Task form as a conversation: one question at a time, answered in chat or by voice.

Pure logic. `start` recognises the request, `answer` takes what the owner said and returns the next question, and
the state between the two is a plain dict that travels with VOID's question in the event log. So the owner can
begin by voice, go on in chat, and lose nothing when V.O.I.D. restarts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from void.memory import looks_like_secret
from void.projects.dag import DEPTHS, SAVE_FOR_DEPTH, default_saves

KIND = "task"
TOPIC_CHARS = 120
NAME_CHARS = 120
GUIDE_CHARS = 3_500
STEPS = ("topic", "name", "guidelines", "online", "depth", "schedule", "time", "saves", "confirm")
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
DEPTH_LABEL = {
    "brief": "Brief",
    "medium": "Medium",
    "deep": "Deep",
    "full": "Full report",
    "thesis": "Thesis",
}
SAVE_LABEL = {
    "note": "Notepad",
    "docx": "Word",
    "sheet": "Spreadsheet",
    "ppt": "PowerPoint",
    "artifact": "Report page",
}
# After this many answers in a row that fit no choice, the owner is let go rather than trapped.
MAX_MISSES = 3

_LEAD = (
    r"^\W*(?:(?:hey|hi|hello|ok|okay|so|well|now|alright|right|yes|yeah|please|void|v\.?o\.?i\.?d\.?|sir|jarvis)"
    r"[\s,.!]+)*"
    r"(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?|please\s+|let'?s\s+|let\s+us\s+|"
    r"i(?:'d|\s+would)?\s+(?:want|like|need)\s+(?:you\s+)?to\s+|i\s+(?:want|need)\s+|help\s+me\s+(?:to\s+)?|"
    r"go\s+ahead\s+and\s+)*"
)
_KIND_WORDS = (
    r"(?:(?:new|weekly|daily|scheduled|recurring|regular|research|background|cited|online|offline|quick|small|"
    r"brief|medium|deep|full|another)\s+)*"
)
_START = re.compile(
    _LEAD + r"(?:(?:schedule|create|make|set\s*up|add|plan|begin|prepare|draft)\s+(?:me\s+|up\s+)?|"
    r"(?:start|do)\s+(?=(?:me\s+)?(?:an?\s+|another\s+)?(?:new|another|weekly|daily|scheduled|recurring|research)\b)"
    r"(?:me\s+)?)?"
    r"(?:a|an|one|another|the|of|some)?\s*" + _KIND_WORDS + r"(?:task|(?:report\s+)?project|report\s+task)\b"
    r"(?!\s*(?:list|lists|manager|bar|board|tracker|template|plan|management|force|scheduler|s\b))"
    r"(?P<rest>.*)$",
    re.IGNORECASE | re.DOTALL,
)
_VERB = re.compile(
    r"\b(schedule|create|make|set\s*up|add|plan|begin|prepare|draft|start|do|need|want|new|another)\b", re.I
)
# Words that mean the task is a file, code or a question about tasks, not a V.O.I.D. task.
_NOT_A_TASK = re.compile(
    r"\b(spreadsheet|excel|python|javascript|typescript|c#|java|react|code|function|script|class|html|webpage|"
    r"website|agents?|agentic|jira|trello|outlook|to-?do|calendar|how\s+(?:do|can|to)|what\s+is|why)\b",
    re.IGNORECASE,
)

_CANCEL = re.compile(
    r"^\W*(?:(?:no|ok|okay|actually|sorry|please|void|sir)[\s,.]+)*(?:cancel(?:\s+(?:it|that|this|the\s+task))?|"
    r"never\s*mind|forget\s+(?:it|that|about\s+it|the\s+task)|stop(?:\s+(?:it|that|this|asking))?|abort|quit|"
    r"drop\s+(?:it|that|the\s+task)|leave\s+it|don'?t\s+(?:bother|create\s+it|make\s+it)|"
    r"that(?:'ll|\s+will)\s+be\s+all|scrap\s+(?:it|that))(?:[\s,.]+(?:please|now|sir|void|thanks))*\W*$",
    re.IGNORECASE,
)
_BACK = re.compile(
    r"^\W*(?:go\s+back|back|previous(?:\s+question)?|undo|one\s+step\s+back|last\s+question)\W*$",
    re.IGNORECASE,
)
_SKIP = re.compile(
    r"^\W*(?:(?:no|just|please|you\s+can)[\s,.]+)*(?:skip(?:\s+(?:it|that|this))?|no|nope|none|nothing(?:\s+\w+)?|"
    r"no\s+name|no\s+thanks?|no\s+thank\s+you|unnamed|leave\s+it(?:\s+(?:blank|empty|unnamed|out|as\s+is))?|"
    r"leave\s+(?:the\s+)?name\s+(?:blank|empty|out)|blank|empty|next|pass|not\s+really|"
    r"(?:name\s+it\s+)?from\s+the\s+topic|without(?:\s+a)?\s+name|n/?a|"
    r"(?:the\s+)?topic\s+(?:says\s+it\s+all|is\s+enough)|that(?:'s|\s+is)\s+(?:it|all|enough))"
    r"(?:[\s,.]+(?:please|sir|void|thanks))*\W*$",
    re.IGNORECASE,
)
_USUAL = re.compile(
    r"\b(usual|default|standard|recommend(?:ed)?|normal\s+one|you\s+(?:choose|pick|decide)|your\s+(?:choice|call)|"
    r"whatever|up\s+to\s+you|as\s+you\s+(?:like|wish|think)|any(?:thing)?|either|don'?t\s+mind)\b",
    re.IGNORECASE,
)
_USUAL_REST = re.compile(
    r"\b(?:usual|defaults?|standard)\b.{0,24}\b(?:rest|everything|remaining|all)\b|"
    r"\b(?:rest|everything|remaining)\b.{0,24}\b(?:usual|defaults?|standard|up\s+to\s+you|you\s+(?:choose|decide|pick))\b|"
    r"\bjust\s+(?:do|make|create|run)\s+it\b",
    re.IGNORECASE,
)
_YES = re.compile(
    r"^\W*(?:yes|yeah|yep|yup|sure|ok|okay|please|please\s+do|do\s+it|do\s+so|go\s+ahead|of\s+course|correct|"
    r"sounds\s+good|perfect|absolutely|definitely|affirmative|that(?:'s|\s+is)\s+(?:right|fine|good|correct))\b",
    re.IGNORECASE,
)
_NO = re.compile(
    r"^\W*(?:no|nope|nah|not\s+(?:now|weekly|really|yet)|never|don'?t|off|just\s+once|once)\b", re.I
)

_OFFLINE = re.compile(
    r"\b(off\s*-?line|no\s+(?:internet|web|search)|without\s+(?:the\s+)?(?:internet|web|searching|research)|"
    r"(?:from\s+)?what\s+you\s+(?:already\s+)?know|own\s+knowledge|local(?:ly)?(?:\s+only)?)\b",
    re.IGNORECASE,
)
_ONLINE = re.compile(
    r"\b(on\s*-?line|internet|web|search(?:ing)?|look\s+it\s+up|current|latest)\b", re.IGNORECASE
)
_DEPTH_WORDS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "thesis",
        re.compile(r"\b(thesis|theses|longest|most\s+detailed|maximum|exhaustive|as\s+deep\s+as)\b", re.I),
    ),
    ("full", re.compile(r"\b(full(?:\s+report)?|complete|whole\s+report|comprehensive)\b", re.I)),
    ("deep", re.compile(r"\b(deep(?:er|ly)?|detailed|in[\s-]depth|thorough(?:ly)?)\b", re.I)),
    ("medium", re.compile(r"\b(medium|mid(?:dle)?|balanced|moderate|normal|average)\b", re.I)),
    ("brief", re.compile(r"\b(brief(?:ly)?|short(?:est)?|quick(?:ly)?|light|summary|small)\b", re.I)),
)
_SAVE_WORDS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("artifact", re.compile(r"\b(artifacts?|report\s+page|web\s*page|html|page)\b", re.I)),
    ("note", re.compile(r"\b(note\s*pad|notes?|text(?:\s+file)?|txt)\b", re.I)),
    ("docx", re.compile(r"\b(word|docx?|document)\b", re.I)),
    ("sheet", re.compile(r"\b(spread\s*sheets?|excel|xlsx|sheets?)\b", re.I)),
    ("ppt", re.compile(r"\b(power\s*point|pptx?|slides?(?:\s+deck)?|deck|presentation)\b", re.I)),
)
_ALL = re.compile(r"\b(all(?:\s+of\s+(?:them|those))?|every(?:thing|\s+one)?|each)\b", re.IGNORECASE)

_DAY_WORDS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(rf"\b(?:{word})s?\b", re.IGNORECASE)
    for word in (
        "monday|mon",
        "tuesday|tues|tue",
        "wednesday|weds|wed",
        "thursday|thurs|thur|thu",
        "friday|fri",
        "saturday|sat",
        "sunday|sun",
    )
)
_DAY_ANY = "(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*"
_DAY_RANGE = re.compile(rf"\b({_DAY_ANY})\s+(?:to|through|till|until|-)\s+({_DAY_ANY})\b", re.IGNORECASE)
_EVERY_DAY = re.compile(
    r"\b(every\s*day|daily|all\s+(?:the\s+)?days|each\s+day|seven\s+days|all\s+week)\b", re.I
)
_WEEKDAYS = re.compile(r"\b(week\s*days|working\s+days|work\s*days|every\s+weekday)\b", re.I)
_WEEKENDS = re.compile(r"\b(week\s*ends?)\b", re.I)
_NUMBER = {
    word: value
    for value, word in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
        "seventeen eighteen nineteen twenty".split()
    )
}
_NUMBER |= {"thirty": 30, "forty": 40, "fifty": 50, "twenty five": 25, "forty five": 45}
_CLOCK = re.compile(
    r"\b(?P<h>\d{1,2})(?:\s*[:.h]\s*(?P<m>\d{2}))?\s*(?P<half>[ap]\.?\s?m\b\.?)?(?!\s*(?:words?|days?|weeks?|%|\d))",
    re.IGNORECASE,
)
_MORNING = re.compile(r"\bmorning\b", re.I)
_LATER = re.compile(r"\b(afternoon|evening|night|tonight)\b", re.I)


@dataclass
class Draft:
    """What the form would hold. None means the owner has not said it yet."""

    topic: str | None = None
    name: str | None = None
    guidelines: str | None = None
    online: bool | None = None
    depth: str | None = None
    days: list[int] | None = None
    """Empty when it should not repeat."""
    hour: int | None = None
    minute: int = 0
    saves: list[str] | None = None

    def as_dict(self) -> dict[str, Any]:
        kept = {k: v for k, v in self.__dict__.items() if v is not None}
        if self.hour is None:
            kept.pop("minute", None)
        return kept

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Draft:
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known)


@dataclass(frozen=True)
class Turn:
    """What to say next. `state` is None once the conversation about this task is over."""

    say: str
    state: dict[str, Any] | None = None
    options: tuple[str, ...] = ()
    create: Draft | None = None
    run: bool = False
    leave: bool = False
    """The owner moved on to something else: answer that message normally."""


def _sir(address: str) -> str:
    return f", {address}" if address else ""


def _clean(text: str) -> str:
    return " ".join(text.split()).strip(" \t\"'“”\u2018\u2019")


def _strip_end(text: str) -> str:
    return re.sub(r"(?:[\s,.!]+(?:please|thanks|thank\s+you|sir|void))*[\s.,!?;:]*$", "", text, flags=re.I)


def _cut(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    head = text[:limit]
    return (head.rsplit(" ", 1)[0] if " " in head else head).rstrip(" ,.;:")


def parse_topic(text: str) -> str:
    """The subject itself, without the words around it: "it should be about solar policy" → "solar policy"."""
    said = _strip_end(_clean(text))
    said = re.sub(
        r"^(?:(?:ok|okay|so|well|um|uh|sure|yes|right|let'?s\s+(?:say|do|go\s+with)|i\s+think|maybe|make\s+it|"
        r"it(?:'s|\s+is|\s+should\s+be)|(?:the\s+)?(?:topic|subject)\s*(?:is|should\s+be|will\s+be|would\s+be|:)?|"
        r"i(?:'d|\s+would)?\s+(?:want|like)(?:\s+it)?(?:\s+to\s+be)?|"
        r"(?:do\s+(?:some\s+)?)?research(?:\s+(?:on|about|into))?|about|on|regarding|around)\b(?!-)[\s,:]*)+",
        "",
        said,
        flags=re.IGNORECASE,
    )
    said = _clean(said)
    return said or _strip_end(_clean(text))


def parse_name(text: str) -> str:
    said = _strip_end(_clean(text))
    said = re.sub(
        r"^(?:(?:ok|okay|yes|yeah|sure|um|uh|please|let'?s)\b[\s,]*)*"
        r"(?:(?:call|name|title)\s+(?:it|this|the\s+task)\s+|(?:the\s+)?name\s+(?:is|should\s+be|it)\s+|"
        r"it(?:'s|\s+should\s+be)\s+(?:called\s+|named\s+)?)?",
        "",
        said,
        flags=re.IGNORECASE,
    )
    return _cut(_clean(said), NAME_CHARS)


def parse_online(text: str) -> bool | None:
    if _OFFLINE.search(text):
        return False
    return True if _ONLINE.search(text) else None


def parse_depth(text: str) -> str | None:
    for depth, pattern in _DEPTH_WORDS:
        if pattern.search(text):
            return depth
    return None


def parse_days(text: str) -> list[int] | None:
    """Weekdays named in the text, Monday first. None when there are none."""
    if _EVERY_DAY.search(text):
        return list(range(7))
    found: set[int] = set()
    if _WEEKDAYS.search(text):
        found |= {0, 1, 2, 3, 4}
    if _WEEKENDS.search(text):
        found |= {5, 6}
    named = {i for i, pattern in enumerate(_DAY_WORDS) if pattern.search(text)}
    for match in _DAY_RANGE.finditer(text):
        ends = [
            next((i for i, p in enumerate(_DAY_WORDS) if p.search(part)), None) for part in match.groups()
        ]
        if ends[0] is not None and ends[1] is not None:
            at = ends[0]
            while at != ends[1]:
                named.add(at)
                at = (at + 1) % 7
    found |= named
    return sorted(found) or None


def _digits(text: str) -> str:
    """Spoken numbers as digits: "nine thirty" → "9:30", "half past nine" → "9:30"."""
    low = re.sub("[-\u2013]", " ", text.lower())
    names = "|".join(sorted(map(re.escape, _NUMBER), key=len, reverse=True))

    def number(word: str) -> int:
        return _NUMBER[word] if word in _NUMBER else int(word)

    any_number = rf"(?:{names}|\d{{1,2}})"
    low = re.sub(
        rf"\bhalf\s+past\s+({any_number})\b", lambda m: f"{number(m.group(1))}:30", low, flags=re.IGNORECASE
    )
    low = re.sub(
        rf"\bquarter\s+past\s+({any_number})\b",
        lambda m: f"{number(m.group(1))}:15",
        low,
        flags=re.IGNORECASE,
    )
    low = re.sub(
        rf"\bquarter\s+to\s+({any_number})\b",
        lambda m: f"{(number(m.group(1)) - 1) % 24}:45",
        low,
        flags=re.IGNORECASE,
    )
    low = re.sub(rf"\b({names})\s+o'?\s?clock\b", lambda m: f"{number(m.group(1))}:00", low)
    low = re.sub(r"\b(\d{1,2})\s+o'?\s?clock\b", r"\1:00", low)
    minutes = "fifteen|thirty|forty five|twenty|ten|forty|fifty|twenty five"
    low = re.sub(
        rf"\b({names})\s+({minutes})\b", lambda m: f"{number(m.group(1))}:{number(m.group(2)):02d}", low
    )
    # "one" is a number only where a time is expected: "at one", never "that one".
    return re.sub(
        rf"\b(at|by|around|about)\s+({names})\b", lambda m: f"{m.group(1)} {number(m.group(2))}", low
    )


def parse_time(text: str, *, alone: bool = False) -> tuple[int, int] | None:
    """Hour and minute. `alone` when a time was asked for, so a bare "nine" or "9" counts."""
    if re.search(r"\b(noon|midday|mid\s+day)\b", text, re.I):
        return 12, 0
    if re.search(r"\bmid\s*night\b", text, re.I):
        return 0, 0
    low = _digits(text)
    if alone:
        low = re.sub(
            r"\b(" + "|".join(sorted(map(re.escape, _NUMBER), key=len, reverse=True)) + r")\b",
            lambda m: str(_NUMBER[m.group(1)]),
            low,
        )
    for match in _CLOCK.finditer(low):
        clear = bool(match.group("m") or match.group("half"))
        led = bool(re.search(r"\b(?:at|by|around|about)\s*$", low[: match.start()]))
        if not (clear or led or alone):
            continue
        hour, minute = int(match.group("h")), int(match.group("m") or 0)
        half = (match.group("half") or "").lower().replace(".", "").replace(" ", "")
        if half == "pm" or (not half and hour < 12 and _LATER.search(low)):
            hour = hour % 12 + 12
        elif half == "am" or (not half and hour == 12 and _MORNING.search(low)):
            hour = hour % 12
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return hour, minute
    if alone:
        # "in the morning" is an answer too, only a loose one.
        if _MORNING.search(low):
            return 9, 0
        if re.search(r"\bafternoon\b", low):
            return 14, 0
        if re.search(r"\bevening\b", low):
            return 18, 0
        if re.search(r"\bnight\b", low):
            return 21, 0
    return None


def parse_saves(text: str) -> list[str]:
    return [kind for kind, pattern in _SAVE_WORDS if pattern.search(text)]


def _absorb(draft: Draft, text: str) -> None:
    """Take every choice a short answer names, so "deep, online, Mondays at nine" answers three questions."""
    if draft.online is None and (online := parse_online(text)) is not None:
        draft.online = online
    if draft.depth is None and (depth := parse_depth(text)) is not None:
        draft.depth = depth
    if draft.days is None and (days := parse_days(text)) is not None:
        draft.days = days
        if (at := parse_time(text)) is not None:
            draft.hour, draft.minute = at
    _settle(draft)


def _settle(draft: Draft) -> None:
    """Thesis needs online research, the same rule as the form."""
    if draft.online is False and draft.depth == "thesis":
        draft.depth = "full"


def _next_step(draft: Draft) -> str:
    if draft.topic is None:
        return "topic"
    if draft.name is None:
        return "name"
    if draft.guidelines is None:
        return "guidelines"
    if draft.online is None:
        return "online"
    if draft.depth is None:
        return "depth"
    if draft.days is None:
        return "schedule"
    if draft.days and draft.hour is None:
        return "time"
    if draft.saves is None:
        return "saves"
    return "confirm"


def join(items: list[str], word: str = "and") -> str:
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} {word} {items[-1]}"


def days_text(days: list[int]) -> str:
    if len(days) == 7:
        return "every day"
    if days == [0, 1, 2, 3, 4]:
        return "every weekday"
    return "every " + join([DAY_NAMES[d] for d in days])


def summary(draft: Draft) -> str:
    """The task in one sentence, as it will be made."""
    depth = draft.depth or "medium"
    when = (
        f"{days_text(draft.days)} at {draft.hour or 0:02d}:{draft.minute:02d}"
        if draft.days
        else "not on a schedule"
    )
    saved = join([SAVE_LABEL[s] for s in (draft.saves or default_saves(depth))])
    named = f" named “{draft.name}”" if draft.name else ""
    where = "online research" if draft.online is not False else "offline"
    return f"{draft.topic}{named}: {DEPTH_LABEL[depth]}, {where}, {when}, saved as {saved}"


def _ask(draft: Draft, address: str, *, lead: str = "", misses: int = 0, asked: str | None = None) -> Turn:
    step = asked or _next_step(draft)
    sir = _sir(address)
    options: tuple[str, ...] = ()
    if step == "topic":
        text = f"Certainly{sir}. What should the topic be?" if not lead else "What should the topic be?"
    elif step == "name":
        text = (
            "Would you like to give the task a name? It is optional. "
            "Say skip to leave it unnamed, and I will take the name from the topic."
        )
        options = ("Skip",)
    elif step == "guidelines":
        text = (
            "What should it cover? Questions to answer, who it is for, anything to leave out. "
            "Say skip if the topic says enough."
        )
        options = ("Skip",)
    elif step == "online":
        text = f"Online research, or offline from what I already know{sir}?"
        options = ("Online research", "Offline")
    elif step == "depth":
        names = [DEPTH_LABEL[d] for d in DEPTHS if not (d == "thesis" and draft.online is False)]
        text = f"{join(names, 'or')}: how deep should I go{sir}?"
        options = tuple(names)
    elif step == "schedule":
        text = (
            "Should it repeat every week? Tell me the days and a time, for example Monday and Thursday at nine, "
            "or say no and it stays a one-time task."
        )
        options = ("No schedule", "Every Monday at 09:00", "Every weekday at 09:00")
    elif step == "time":
        text = f"At what time {days_text(draft.days or [])}?"
        options = ("09:00", "12:00", "18:00")
    elif step == "saves":
        depth = draft.depth or "medium"
        allowed = [SAVE_LABEL[s] for s in SAVE_FOR_DEPTH[depth]]
        usual = join([SAVE_LABEL[s] for s in default_saves(depth)])
        text = (
            f"{join(allowed, 'or')} are available at this depth. Name one or more, or say the usual, "
            f"which is {usual}. How should I save it{sir}?"
        )
        options = ("The usual", *allowed, "All of them") if len(allowed) > 1 else ("The usual", *allowed)
    else:
        text = (
            f"So: {summary(draft)}. Activate and run, only activate, change something, or cancel. "
            f"What will it be{sir}?"
        )
        options = ("Activate and run", "Only activate", "Cancel")
        step = "confirm"
    state: dict[str, Any] = {"kind": KIND, "step": step, "draft": draft.as_dict()}
    if misses:
        state["misses"] = misses
    return Turn(say=f"{lead} {text}".strip(), state=state, options=options)


def resume(draft: Draft, step: str, address: str = "") -> Turn:
    """The question that was open when the owner talked about something else."""
    return _ask(draft, address, lead="Where we left off.", asked=step if step in STEPS else None)


def wants_task(text: str) -> bool:
    """True for "schedule a task", "make a new weekly task about X". Not for questions or files about tasks."""
    return _request(text) is not None


def _request(text: str) -> str | None:
    said = _clean(text)
    if len(said) > 600:
        return None
    match = _START.match(said)
    if match is None or not _VERB.search(said[: match.start("rest")]):
        return None
    head, rest = said[: match.start("rest")], match.group("rest").strip()
    # The words around the request decide, not the topic: "a task about Python" is still a task.
    subject = re.split(r"\b(?:about|on|for|regarding|called|named)\b", rest, maxsplit=1, flags=re.I)[0]
    if _NOT_A_TASK.search(head) or _NOT_A_TASK.search(subject):
        return None
    if re.match(r"^(?:manager|list)\b", rest, re.IGNORECASE):
        return None
    return rest


_TAIL = (
    r"(?=\s+(?:every|each|on\s+(?:mon|tue|wed|thu|fri|sat|sun|week)|daily|weekly|at\s+\d|and\s+(?:save|run|make|"
    r"name|call)|with\s+(?:a\s+)?(?:brief|medium|deep|full|thesis|word|note)|called|named|(?:save|saved)\s+(?:it\s+)?"
    r"as|offline|online|in\s+(?:brief|medium|deep|depth)|using)\b|[.;!?]|$)"
)


def start(text: str, address: str = "") -> Turn | None:
    """The first question, or None when this is not a request for a new task. Takes what was already said."""
    rest = _request(text)
    if rest is None:
        return None
    draft = Draft()
    named = re.search(r"\b(?:called|named|name\s+it|call\s+it)\s+[\"“']?(.+?)[\"”']?" + _TAIL, rest, re.I)
    if named:
        draft.name = parse_name(named.group(1)) or None
    about = re.search(
        r"\b(?:about|regarding|on\s+the\s+topic\s+of|topic\s*:?|to\s+research|researching|for\s+researching|"
        r"on(?!\s+(?:mon|tue|wed|thu|fri|sat|sun|week|line)))\s+(?P<t>.+?)" + _TAIL,
        rest,
        re.IGNORECASE,
    )
    if about:
        topic = parse_topic(about.group("t"))
        # "a topic I name" is a promise of a topic, not a topic.
        if topic and not re.fullmatch(
            r"(?:a|the|my|some)?\s*(?:topic|subject)?(?:\s+(?:i|you).*)?", topic, re.I
        ):
            draft.topic = _cut(topic, TOPIC_CHARS)
    around = text if draft.topic is None else text.replace(draft.topic, " ")
    _absorb(draft, around)
    if draft.topic and looks_like_secret(draft.topic):
        draft.topic = None
    lead = f"Certainly{_sir(address)}. {_heading(draft.topic)}." if draft.topic else ""
    return _ask(draft, address, lead=lead)


def _heading(text: str) -> str:
    return text[:1].upper() + text[1:]


_CHANGE: tuple[tuple[str, str], ...] = (
    ("topic", r"topic|subject"),
    ("name", r"name|title"),
    ("guidelines", r"cover(?:age)?|guidelines?|details?|instructions?"),
    ("online", r"online|offline|research\s+mode|internet"),
    ("schedule", r"schedule|days?|time|week(?:ly)?"),
    ("saves", r"sav(?:e|es|ing)|formats?|files?"),
    ("depth", r"depth|length"),
)


def _changed_step(text: str) -> str | None:
    if not re.search(
        r"\b(change|edit|fix|different|instead|wrong|not\s+right|actually|make\s+it|set)\b", text, re.I
    ):
        return None
    return next((step for step, words in _CHANGE if re.search(rf"\b(?:{words})\b", text, re.I)), None)


def _clear(draft: Draft, step: str) -> None:
    if step in ("schedule", "time"):
        draft.days = None if step == "schedule" else draft.days
        draft.hour, draft.minute = None, 0
    elif step == "depth":
        draft.depth = draft.saves = None
    elif step != "confirm":
        setattr(draft, step, None)


def _before(draft: Draft, step: str) -> str | None:
    order = [s for s in STEPS if s != "time" or draft.days]
    at = order.index(step) if step in order else 0
    return order[at - 1] if at > 0 else None


def answer(state: dict[str, Any], text: str, address: str = "") -> Turn:
    """Take the owner's answer to the question in `state`."""
    draft = Draft.from_dict(dict(state.get("draft") or {}))
    step = str(state.get("step") or "topic")
    misses = int(state.get("misses") or 0)
    said = _clean(text)
    sir = _sir(address)
    # "Leave it" at an optional question leaves it blank; everywhere else it means drop the task.
    optional = step in ("name", "guidelines") and bool(_SKIP.match(said))
    if _CANCEL.match(said) and not optional:
        return Turn(say=f"Very good{sir}. No task was made.")
    if _BACK.match(said):
        before = _before(draft, step)
        if before is None:
            return _ask(draft, address, lead="That was the first question.")
        _clear(draft, before)
        return _ask(draft, address)
    if step not in ("topic", "name", "guidelines") and _USUAL_REST.search(said):
        draft.online = True if draft.online is None else draft.online
        draft.depth = draft.depth or "medium"
        draft.days = [] if draft.days is None else draft.days
        if draft.days and draft.hour is None:
            draft.hour = 9
        draft.saves = draft.saves or default_saves(draft.depth)
        return _ask(draft, address)
    turn = _STEP[step if step in _STEP else "topic"](draft, said, address)
    if turn is not None:
        return turn
    misses += 1
    if misses >= MAX_MISSES:
        return Turn(say="", leave=True)
    again = _ask(draft, address, misses=misses, asked=step)
    lead = f"I did not catch a choice there{sir}. " if misses == 1 else "Say cancel to drop the task. "
    return Turn(say=lead + again.say, state=again.state, options=again.options)


def _on_topic(draft: Draft, said: str, address: str) -> Turn | None:
    topic = parse_topic(said)
    if len(topic) < 2:
        return None
    if looks_like_secret(topic):
        return _ask(
            draft, address, lead="That looks like a password or a key, so I will not keep it.", asked="topic"
        )
    draft.topic = _cut(topic, TOPIC_CHARS)
    if len(topic) > TOPIC_CHARS and draft.guidelines is None:
        # A whole brief was given as the topic; keep all of it.
        draft.guidelines = _cut(topic, GUIDE_CHARS)
    return _ask(draft, address, lead=f"{_heading(draft.topic)}. Noted.")


def _on_name(draft: Draft, said: str, address: str) -> Turn | None:
    if _SKIP.match(said):
        draft.name = ""
        return _ask(draft, address, lead="Unnamed it is.")
    if looks_like_secret(said):
        return _ask(draft, address, lead="That looks like a password or a key, so I will not keep it.")
    draft.name = parse_name(said)
    return _ask(draft, address, lead=f"“{draft.name}”." if draft.name else "")


def _on_guidelines(draft: Draft, said: str, address: str) -> Turn | None:
    if _SKIP.match(said):
        draft.guidelines = ""
        return _ask(draft, address)
    if looks_like_secret(said):
        return _ask(draft, address, lead="That looks like a password or a key, so I will not keep it.")
    draft.guidelines = _cut(said, GUIDE_CHARS)
    return _ask(draft, address, lead="Understood.")


def _on_online(draft: Draft, said: str, address: str) -> Turn | None:
    _absorb(draft, said)
    if draft.online is None:
        if _USUAL.search(said) or _YES.match(said):
            draft.online = True
        elif _NO.match(said):
            draft.online = False
        else:
            return None
        _settle(draft)
    return _ask(draft, address)


def _on_depth(draft: Draft, said: str, address: str) -> Turn | None:
    asked = parse_depth(said)
    if asked is None:
        if not _USUAL.search(said):
            return None
        asked = "medium"
    if asked == "thesis" and draft.online is False:
        again = _ask(draft, address, lead="A thesis needs online research, and this one is offline.")
        return again
    draft.depth = asked
    _absorb(draft, said)
    return _ask(draft, address)


def _on_schedule(draft: Draft, said: str, address: str) -> Turn | None:
    days = parse_days(said)
    if days is None and (at := parse_time(said)) is not None and not _NO.match(said):
        # A time without a day: keep it and ask only for the days.
        draft.hour, draft.minute = at
        return _ask(
            draft, address, lead=f"{at[0]:02d}:{at[1]:02d} it is, but on which days?", asked="schedule"
        )
    if days is None:
        if (
            _NO.match(said)
            or _SKIP.match(said)
            or re.search(r"\b(no\s+schedule|one[\s-]time|once|manual)\b", said, re.I)
        ):
            draft.days, draft.hour, draft.minute = [], None, 0
            return _ask(draft, address)
        if _YES.match(said) or _USUAL.search(said) or re.search(r"\bweekly|every\s+week\b", said, re.I):
            return _ask(draft, address, lead="Gladly.", asked="schedule")
        return None
    draft.days = days
    if (at := parse_time(said)) is not None:
        draft.hour, draft.minute = at
    return _ask(draft, address)


def _on_time(draft: Draft, said: str, address: str) -> Turn | None:
    at = parse_time(said, alone=True)
    if at is None:
        if not _USUAL.search(said):
            return None
        at = (9, 0)
    draft.hour, draft.minute = at
    return _ask(draft, address)


def _on_saves(draft: Draft, said: str, address: str) -> Turn | None:
    depth = draft.depth or "medium"
    allowed = SAVE_FOR_DEPTH[depth]
    asked = parse_saves(said)
    if not asked:
        if _ALL.search(said):
            asked = list(allowed)
        elif _USUAL.search(said) or _SKIP.match(said) or _YES.match(said):
            asked = default_saves(depth)
        else:
            return None
    kept = [s for s in allowed if s in asked]
    refused = [SAVE_LABEL[s] for s in asked if s not in allowed]
    if not kept:
        return _ask(draft, address, lead=f"{join(refused)} is not available at {DEPTH_LABEL[depth]} depth.")
    draft.saves = kept
    lead = f"{join(refused)} needs more depth, so I left it out." if refused else ""
    return _ask(draft, address, lead=lead)


def _on_confirm(draft: Draft, said: str, address: str) -> Turn | None:
    if (step := _changed_step(said)) is not None:
        # "make it deep" already holds the new value; "change the depth" does not.
        before = draft.as_dict()
        _clear(draft, step)
        if step not in ("topic", "name", "guidelines"):
            _absorb(draft, said)
        if draft.as_dict() == before:
            _clear(draft, step)
        return _ask(draft, address)
    if _new_choice(draft, said):
        return _ask(draft, address)
    only = bool(
        re.search(r"\b(only|just)\s+(?:activate|save|create|make|keep)\b|\bactivate\s+only\b|"
                  r"\b(?:don'?t|do\s+not|without)\s+run|\b(later|not\s+now|not\s+yet)\b", said, re.I)
    )  # fmt: skip
    runs = bool(
        re.search(r"\b(run|start|now|go|right\s+away|straight\s+away|immediately|both)\b", said, re.I)
    )
    if only:
        return Turn(say="", create=draft, run=False)
    if runs:
        return Turn(say="", create=draft, run=True)
    if re.search(r"\b(activate|schedule|create|save|make)\b", said, re.I):
        return Turn(say="", create=draft, run=False)
    if _YES.match(said):
        # A scheduled task waits for its time. One without a schedule would otherwise never do anything.
        return Turn(say="", create=draft, run=not draft.days)
    if _NO.match(said):
        return Turn(say=f"Very good{_sir(address)}. No task was made.")
    return None


def _new_choice(draft: Draft, said: str) -> bool:
    """Take a choice named while confirming ("deep, every Monday at nine"). False when it changes nothing."""
    picked = Draft()
    _absorb(picked, said)
    changed = False
    if picked.depth is not None and picked.depth != draft.depth:
        draft.depth = picked.depth
        draft.saves = [s for s in draft.saves or [] if s in SAVE_FOR_DEPTH[picked.depth]] or None
        changed = True
    if picked.online is not None and picked.online != draft.online:
        draft.online = picked.online
        changed = True
    if picked.days is not None and (picked.days, picked.hour) != (draft.days, draft.hour):
        draft.days = picked.days
        if picked.hour is not None:
            draft.hour, draft.minute = picked.hour, picked.minute
        changed = True
    _settle(draft)
    return changed


_STEP = {
    "topic": _on_topic,
    "name": _on_name,
    "guidelines": _on_guidelines,
    "online": _on_online,
    "depth": _on_depth,
    "schedule": _on_schedule,
    "time": _on_time,
    "saves": _on_saves,
    "confirm": _on_confirm,
}
