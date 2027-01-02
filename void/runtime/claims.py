"""A reply that says a file was deleted, a message sent or an alarm set is only allowed to stand after a tool did it.

A language model that finds no tool for a job sometimes tells the story of the job instead. For a file that was
"deleted" or a mail that was "sent" such a story does harm: the owner relies on it. So the reply is read before it is
shown, and a story is replaced by what is true.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

# Tools that can do almost anything on this PC: by mouse and keyboard, in the browser, or by code.
_HANDS = frozenset(
    {
        "app_control",
        "browser_click",
        "browser_type",
        "run_personal_script",
        "run_project",
        "run_python",
        "run_script",
        "run_shell",
        "screen_click",
        "screen_click_at",
        "screen_keys",
        "screen_press",
        "screen_type",
    }
)

_THING = (
    r"(?:files?|folders?|director(?:y|ies)|documents?|photos?|pictures?|images?|screenshots?|videos?|songs?|shortcuts?|"
    r"apps?|applications?|programs?|games?|software|drivers?|downloads?|desktop|recycle\s*bin|trash|cache|cookies|"
    r"history|e-?mails?|messages?|inbox|contacts?|tabs?|disks?|drives?|usb|pc|computer|laptop|"
    r"[\w-]+\.(?:pdf|docx?|xlsx?|pptx?|txt|md|csv|jpe?g|png|gif|webp|mp[34]|wav|mkv|mov|zip|rar|7z|exe|msi|iso|html?|py|json))"
)


# An order stands at the start of a sentence, or behind words such as these. "Files to delete" is no order.
_ORDER = (
    r"(?:^|[.,;:!?\n]\s*|"
    r"\b(?:please|you|you\s+to|and|then|also|now|just|go|void|hey|okay?|let['\u2019]?s|want\s+to|need\s+to)\s+)"
)
_ADVERB = r"(?:(?:now|just|already|also|all|successfully|permanently|safely|been)\s+)*"


@dataclass(frozen=True)
class _Deed:
    """One kind of thing a model likes to say it has done."""

    ask: re.Pattern[str]
    done: re.Pattern[str]
    tools: frozenset[str]
    infinitive: str
    by_hand: str


def _ask(words: str) -> re.Pattern[str]:
    return re.compile(_ORDER + words, re.I)


def _done(verbs: str, others: str = "") -> re.Pattern[str]:
    """ "I have deleted …", "… has been deleted", "… is deleted.", "Deleted the …", "Done, deleted." """
    return re.compile(
        rf"\bI(?:['\u2019]ve|\s+have)?\s+{_ADVERB}"
        rf"(?:(?:located|found|identified|selected|opened|went)\s+(?:\w+\s+){{0,3}}and\s+(?:\w+ly\s+)?)?(?:{verbs})\b"
        rf"|\b(?:has|have)\s+{_ADVERB}been\s+{_ADVERB}(?:{verbs})\b"
        rf"|\b(?:is|are)\s+now\s+{_ADVERB}(?:{verbs})\b|\b(?:was|were)\s+successfully\s+(?:{verbs})\b"
        rf"|(?<!that )(?<!which )\b(?:is|are)\s+(?:{verbs})(?=\s*[.!,;]|\s+from\b|\s*$)"
        rf"|(?:^|[.!\n,:]\s*)(?:successfully\s+)?(?!set\b)(?:{verbs})(?=\s*[.!]|\s+(?:the|your|that|it|all|them|both)\b|\s*$)"
        + (f"|{others}" if others else ""),
        re.I,
    )


_DEEDS = (
    _Deed(
        _ask(
            rf"(?:delete|remove|erase|trash|wipe|clear|empty|get\s+rid\s+of|throw\s+(?:away|out)|bin)\b.{{0,80}}?\b{_THING}\b"
        ),
        _done(
            r"deleted|removed|erased|trashed|wiped|cleared|emptied|got(?:ten)?\s+rid\s+of",
            r"\b(?:is|are)\s+(?:now\s+)?(?:gone|no\s+longer\s+(?:there|present|on|in))\b|"
            r"\bmoved\s+(?:\S+\s+){1,8}?(?:to|into)\s+the\s+(?:recycle\s+bin|trash)\b",
        ),
        _HANDS | {"forget_memory"},
        "delete files or programs",
        "In File Explorer, click it once and press Delete; it then goes to the Recycle Bin.",
    ),
    _Deed(
        _ask(
            rf"(?:move|rename|copy|sort|organi[sz]e|tidy|clean\s+up|back\s*up|zip|unzip|extract)\b.{{0,80}}?\b{_THING}\b"
        ),
        _done(
            r"moved|renamed|copied|sorted|organi[sz]ed|tidied|cleaned(?:\s+up)?|backed\s+up|zipped|unzipped|extracted"
        ),
        _HANDS,
        "move, rename or copy files",
        "In File Explorer, drag it to the folder, or press F2 to give it another name.",
    ),
    _Deed(
        _ask(
            r"(?:(?:send|forward|submit|publish)\b|(?:e-?mail|text|message|whatsapp)\s+(?:my|him|her|them|(?-i:[A-Z])\w+)\b|"
            r"post\b.{0,60}\b(?:on|to)\b)"
        ),
        re.compile(
            rf"\bI(?:['\u2019]ve|\s+have)?\s+{_ADVERB}(?:sent|e-?mailed|forwarded|messaged|texted|submitted|posted|published)\b"
            r"|\b(?:it|e-?mail|message|mail|post|text|file|form|document|report)\b[^.!?\n]{0,60}"
            r"\b(?:(?:has|have)\s+(?:now\s+)?been\s+(?:successfully\s+)?(?:sent|forwarded|submitted|posted|published)|is\s+(?:now\s+)?on\s+its\s+way)\b"
            r"|(?:^|[.!\n]\s*)(?:message|e-?mail|mail)?\s*(?:sent|posted)\s*[.!]",
            re.I,
        ),
        _HANDS,
        "send or post anything",
        "I can write the text here, and you send it yourself.",
    ),
    _Deed(
        _ask(
            r"(?:(?:un)?install\b|(?:update|upgrade)\b.{0,60}?\b(?:windows|drivers?|apps?|programs?|software|firmware|bios)\b)"
        ),
        _done(r"(?:un)?installed|updated|upgraded|removed"),
        _HANDS,
        "install, update or remove a program",
        "In Windows, Settings \u2192 Apps \u2192 Installed apps lists every program, with Uninstall beside it; "
        "new ones come from the Microsoft Store or from the maker's own page.",
    ),
    _Deed(
        _ask(
            r"(?:remind\s+me\b|wake\s+me\b|(?:set|create|add|make|start|put|schedule)\b.{0,60}?"
            r"\b(?:alarms?|timers?|reminders?|my\s+calendar|appointments?)\b)"
        ),
        _done(
            r"set(?:\s+up)?|scheduled|created|added|started",
            r"\bI(?:['\u2019]ll|\s+will)\s+(?:remind|wake|alert|notify|let\s+you\s+know)\b",
        ),
        _HANDS | {"activate_project", "create_project"},
        "set an alarm, a timer or a reminder",
        "The Clock app in Windows has both: Alarm for a time of day, Timer for a countdown.",
    ),
    _Deed(
        _ask(
            r"(?:(?:book|order|buy|purchase|reserve)\s+(?:me|us|a|an|the|my|some|two|three|four|\d+|this|these|it)\b.{0,60}?"
            r"\b(?:tickets?|flights?|hotels?|rooms?|tables?\s+(?:for|at)|taxi|cab|uber|trains?|seats?|pizzas?|food|dinner|lunch|"
            r"groceries|it|this|these|one|online|amazon|ebay)\b|pay\s+(?:my|the|this|for)\b|"
            r"(?:cancel|renew)\s+(?:my|the|this)\b|(?:un)?subscribe\s+(?:me|to|from)\b)"
        ),
        _done(
            r"booked|bought|purchased|paid|reserved|cancell?ed|renewed|subscribed|unsubscribed",
            r"\bI(?:['\u2019]ve|\s+have)\s+(?:now\s+|just\s+)?ordered\b|\border\b[^.!?\n]{0,40}\b(?:is\s+confirmed|has\s+been\s+placed)\b",
        ),
        frozenset(),
        "book, buy, pay for or cancel anything",
        "I never press a button that costs money or ends a contract. I can find the page for you, and you press it.",
    ),
)
# Work on words in the chat, not on things on the PC: "remove the pictures section from this essay".
_ON_WORDS = re.compile(
    r"\b(?:paragraphs?|sentences?|sections?|lines?|words?|texts?|essay|letter|list|tables?|columns?|rows?|slides?|deck|"
    r"chapters?|code|functions?|class|script|paste[ds]?|poem|story|article|summary|draft|report|presentation|sheet)\b",
    re.I,
)
_FILE_NAME = re.compile(r"[\w()-]+\.[a-z0-9]{2,5}\b", re.I)
# "How do I delete a folder?" wants an explanation, and the explanation may use all of these words.
_QUESTION = re.compile(
    r"^\s*(?:how|what|why|when|where|which|who|is|are|was|were|does|did|do\s+(?:you|i|we)|should|explain|tell\s+me\s+(?:how|why|what|about))\b",
    re.I,
)
_SHOWN_ONLY = re.compile(r"```.*?```|`[^`]*`|\u201c[^\u201d]*\u201d|\"[^\"\n]*\"|^>.*$", re.S | re.M)
_NOT = re.compile(
    r"\b(?:not|n['\u2019]t|cannot|never|nothing|unable|without|if|once|until|before|when|after|would|could|should|may|might|can|to)\b"
    r"[^.!?\n]{0,60}$",
    re.I,
)


@dataclass(frozen=True)
class Claim:
    """A deed the reply tells of, which no tool of this turn did."""

    words: str
    infinitive: str
    by_hand: str

    @property
    def correction(self) -> str:
        """Goes back to the model, once."""
        return (
            f"[VOID: That is not true. You wrote \u201c{self.words}\u201d, but no tool of this turn did it, so nothing "
            "has happened. If one of your tools can do it, call it now. If none can, tell the owner in two short "
            "sentences that it was not done and how they do it themselves. Do not say that it is done.]"
        )

    @property
    def honest(self) -> str:
        """Stands in the chat when the model keeps to its story."""
        return f"I have not done that: I cannot {self.infinitive} from here. {self.by_hand}"


def _asked_for(asked: str) -> list[_Deed]:
    if _QUESTION.search(asked) or len(asked) > 600:
        return []
    on_words = bool(_ON_WORDS.search(_FILE_NAME.sub(" ", asked)))
    return [d for n, d in enumerate(_DEEDS) if not (on_words and n < 2) and d.ask.search(asked)]


def wanted(asked: str) -> bool:
    """The owner asks for one of these deeds. The reply is then read before it is shown."""
    return bool(_asked_for(asked))


def subject(asked: str, history: list[dict[str, Any]]) -> str:
    """What is asked for. "Yes, do it" is about the message before."""
    if wanted(asked) or len(asked.split()) > 8:
        return asked
    before = next((str(m.get("content") or "") for m in reversed(history) if m.get("role") == "user"), "")
    return before if wanted(before) else asked


def untrue(asked: str, answer: str, verified: set[str]) -> Claim | None:
    """The deed that `answer` says was done for `asked`, and that no tool in `verified` can have done."""
    told = _SHOWN_ONLY.sub(lambda m: re.sub(r"[^\n]", "\u2026", m.group()), answer)
    for deed in _asked_for(asked):
        if deed.tools & verified:
            continue
        for found in deed.done.finditer(told):
            start = max(told.rfind(mark, 0, found.start() + 1) for mark in ".!?\n") + 1
            if _NOT.search(told[start : found.start()]):
                continue
            end = min((i for mark in ".!?\n" if (i := told.find(mark, found.end())) >= 0), default=len(told))
            return Claim(answer[start:end].strip()[:160], deed.infinitive, deed.by_hand)
    return None
