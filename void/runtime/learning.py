"""What V.O.I.D. keeps about its owner: a wish they ask it to remember, and what it picks up from the conversation.

The model only fills in a form. What it writes is kept when the owner's own words carry it, and never when it looks
like a secret, a single request, or something private nobody asked to have kept.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from void.memory import looks_like_secret
from void.personal.classify import FOLDERS

Kind = Literal["fact", "preference", "routine", "decision", "note"]
MAX_TEXT = 240
MAX_MESSAGE = 1_200
"""A longer message is mostly pasted text, which says little about the owner."""
AT_ONCE = 3

_KEEP = re.compile(
    r"\b(?:remember|memori[sz]e|keep\s+(?:this\s+|that\s+)?in\s+mind|(?:please\s+)?note\s+(?:that|this)|don'?t\s+forget|"
    r"make\s+a\s+(?:mental\s+)?note|(?:save|store|put|add|keep|write)\s+(?:this|that|it)\s+(?:down\s+)?(?:in|to|into)\s+"
    r"(?:your\s+|the\s+)?memory|from\s+now\s+on)\b",
    re.IGNORECASE,
)
_ASKS = re.compile(
    r"\b(?:do|did|can|could|will|would)\s+you\s+(?:still\s+|even\s+)?(?:remember|recall)\b(?!\s+that\b)|"
    r"\bwhat\s+(?:do|did|can)\s+you\s+(?:remember|recall|know)\b|\bi\s+(?:don'?t|do\s+not|can'?t|cannot|didn'?t)\s+remember\b|"
    r"\bremember\s+(?:when|what|who|where|how|which)\b[^.!]*\?",
    re.IGNORECASE,
)
# "Remember I hate calls, and what is two plus two?" keeps something and asks something else.
_THEN_ASKS = re.compile(
    r"[.!;,]\s*(?:(?:and|so|but|also|now|then|by\s+the\s+way)[\s,]+)*(?:what|who|when|where|why|how|which|can|could|is|are|"
    r"am|do|does|did|will|would|should|may|have|has)\b[^?]*\?\s*$",
    re.IGNORECASE,
)
# "Remember to buy milk at five" is a reminder and "make a note in Notepad" a file; both have their own way.
_OTHER = re.compile(
    r"\b(?:remind|reminder|alarm|timer)\b|"
    r"\b(?:in|into|to|as|with|make|create|write|open)\s+(?:an?\s+|the\s+|my\s+)?(?:new\s+)?"
    r"(?:notepad|word|excel|spreadsheet|document|docx|pdf|file)\b|"
    r"\b(?:forget|delete|remove|erase)\b.{0,40}\bmemor(?:y|ies)\b",
    re.IGNORECASE,
)


def is_a_note(said: str) -> bool:
    """The owner asks to keep something in mind, in so many words."""
    keep = _KEEP.search(said)
    return (
        len(said) <= MAX_MESSAGE
        and keep is not None
        and (not said.rstrip().endswith("?") or _THEN_ASKS.search(said, keep.end()) is not None)
        and not _ASKS.search(said)
        and not _OTHER.search(said)
    )


class Note(BaseModel):
    text: str = Field(min_length=4, max_length=600)
    kind: Kind = "fact"
    folder: str = "notes"
    say: str = ""
    more: bool = False
    """The message also asks for something else."""


class Lesson(BaseModel):
    text: str = Field(min_length=4, max_length=600)
    words: str = ""
    kind: Kind = "fact"
    folder: str = "notes"
    replaces: int = 0
    private: bool = False
    """About health, faith, politics, love life, money or a secret. Kept only when the owner asks for it."""


class Lessons(BaseModel):
    learned: list[Lesson] = Field(default_factory=list)


_KIND = {"type": "string", "enum": ["fact", "preference", "routine", "decision"]}
_FOLDER = {"type": "string", "enum": [f for f in FOLDERS if f != "learning"]}
_TEXT = {"type": "string"}


def _form(fields: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "properties": fields, "required": list(fields)}


NOTE_FORM = _form(
    {"text": _TEXT, "kind": _KIND, "folder": _FOLDER, "say": _TEXT, "more": {"type": "boolean"}}
)
LESSON_FORM = _form(
    {
        "learned": {
            "type": "array",
            "maxItems": AT_ONCE,
            "items": _form(
                {
                    "words": _TEXT,
                    "text": _TEXT,
                    "kind": _KIND,
                    "folder": _FOLDER,
                    "replaces": {"type": "integer"},
                    "private": {"type": "boolean"},
                }
            ),
        }
    }
)

_FOLDERS_ARE = (
    "persona (how to address them and how to talk to them), displays (monitors and their brightness), music (songs and "
    "players), lighting (lamps and light effects), voice (hearing and speaking aloud), safety (what must not be "
    "touched), apps (programs, windows, tabs and websites), tasks (their routines, and how work, documents and answers "
    "should be), "
    "notes (people, places, dates, belongings, and everything else)"
)
_STARTS = re.compile(
    r"^V\.?O\.?I\.?D\.?\s+(?:\w+\s+){0,2}?(?:remembers?|notes?|knows?|saves?|keeps?\s+in\s+mind)\s+that\s+",
    re.IGNORECASE,
)

_NOTE = """You are V.O.I.D., the assistant on this PC. Your owner asks you to keep something in your memory. \
Their words, taken down from speech or typed:

<<<
{said}
>>>
{before}
Fill in the form:
- text: what to keep, as one or two short complete sentences about "the owner". Keep every condition, name, number \
and exception they gave. Leave out filler, repetition and whatever they only want done or answered now. Add nothing \
they did not say. The sentence starts with "The owner", and in it you are "V.O.I.D.", never "I".
- kind: preference (how they like things or how you should work), routine (something that comes back), decision, fact.
- folder: {folders}.
- say: one short natural sentence you answer them with, using "I" and "you", that shows what you will do or know from \
now on. No greeting and no question.
- more: true only when the message also asks for something to be done or answered right now, besides remembering."""

_LEARN = """You look over what the owner of this PC said to their assistant V.O.I.D. and pick out what will still be \
useful in later conversations.

Worth keeping: who the owner is, their work, studies and projects, people and pets in their life, what they like and \
dislike, how they want V.O.I.D. to work or answer, their habits and routines, the devices and programs they own, and \
corrections of something V.O.I.D. got wrong about them.
Not worth keeping: the request itself, questions they asked, things that are only true today, moods, complaints about \
one answer, guesses, general knowledge, and anything about health, religion, politics, money or passwords.
Most conversations contain nothing worth keeping. Then "learned" is an empty list.

Already known:
{known}

The conversation:
{talk}

For each thing worth keeping, at most {most}:
- words: the owner's exact words that say it, copied from the conversation.
- text: the same as one short sentence that starts with "The owner". Nothing the words do not say.
- kind: preference, routine, decision or fact.
- folder: {folders}.
- replaces: the number of the known line that this corrects or completes, else 0. Leave out what is already known.
- private: true when it is about health, an illness, faith, politics, love life, money or a secret."""


def note_prompt(said: str, before: Sequence[str] = ()) -> str:
    earlier = "\n".join(f"- {' '.join(b.split())[:400]}" for b in before if b.strip())
    return _NOTE.format(
        said=said.strip(),
        before=f"\nWhat was said just before, only to understand what they mean:\n{earlier}\n"
        if earlier
        else "",
        folders=_FOLDERS_ARE,
    )


@dataclass(frozen=True)
class Turn:
    said: str
    """The owner's words, or V.O.I.D.'s when `mine`."""
    mine: bool = False


def learn_prompt(talk: Sequence[Turn], known: Sequence[str]) -> str:
    lines = [
        f"{'V.O.I.D.' if t.mine else 'Owner'}: {' '.join(t.said.split())[: 200 if t.mine else MAX_MESSAGE]}"
        for t in talk
        if t.said.strip()
    ]
    return _LEARN.format(
        known="\n".join(f"{n}. {' '.join(k.split())[:200]}" for n, k in enumerate(known, start=1))
        or "(nothing)",
        talk="\n".join(lines),
        most=AT_ONCE,
        folders=_FOLDERS_ARE,
    )


_WORD = re.compile(r"[^\W_]+")
_PRIVATE = re.compile(
    r"\b(?:passwords?|passcode|pin\s+(?:code|number)|cvv|iban|account\s+number|salary|debts?|loan|diagnos\w+|depress\w+|"
    r"diabet\w+|cancer|allerg\w+|asthma|anxiety|therap\w+|medic\w+|pregnan\w+|illness|disease|disorder|religio\w+|"
    r"church|mosque|temple|vot(?:e|es|ed|ing)|politic\w+|"
    r"sexual\w*|bank\s+(?:account|balance))\b",
    re.IGNORECASE,
)
_ONCE = re.compile(
    r"\b(?:asked|asks|is\s+asking|requested|requests|wanted\s+to\s+know|wants\s+to\s+know|is\s+(?:currently\s+)?looking\s+for|"
    r"today|tonight|tomorrow|right\s+now|this\s+(?:morning|afternoon|evening|time)|at\s+the\s+moment|currently|"
    r"is\s+(?:frustrated|angry|annoyed|upset|happy|unhappy|dissatisfied))\b",
    re.IGNORECASE,
)
_ABOUT_SELF = re.compile(
    r"\b(?:i|i'?m|i'?ve|me|my|mine|we|our|us|always|never|every|from\s+now\s+on|instead|don'?t|stop|call)\b",
    re.IGNORECASE,
)
_OWN_NAMES = {"the", "owner", "owner's", "owners", "void", "v", "o", "i", "d", "pc"}


def _words(text: str) -> list[str]:
    return _WORD.findall(text.casefold().replace("'", "").replace("\u2019", ""))


def carried(lesson: Lesson, messages: Sequence[str]) -> bool:
    """True when the owner really said it: the quote is theirs, and so is every name and number."""
    quote = _words(lesson.words)
    if lesson.private or len(quote) < 3 or not _ABOUT_SELF.search(lesson.words):
        return False
    source = next((m for m in messages if _covers(_words(m), quote)), None)
    if source is None:
        return False
    if looks_like_secret(lesson.text) or looks_like_secret(source) or len(lesson.text) > MAX_TEXT:
        return False
    if any(p.search(lesson.text) for p in (_PRIVATE, _ONCE)):
        return False
    said = {w for m in messages for w in _words(m)}
    names = re.findall(r"(?<![.!?]\s)(?<!^)\b[A-Z][^\W_]*|\b\d[\d.,:]*", lesson.text)
    return all(w in said for name in names for w in _words(name) if w not in _OWN_NAMES)


def _covers(message: list[str], quote: list[str]) -> bool:
    """The quote stands in the message, word for word or with a slip or two."""
    joined, wanted = " ".join(message), " ".join(quote)
    if wanted in joined:
        return True
    there = set(message)
    return len(quote) >= 6 and sum(w in there for w in quote) >= 0.9 * len(quote)


def read_note(raw: str) -> Note | None:
    """The filled-in form, or None when it is unusable."""
    try:
        note = Note.model_validate(json.loads(raw))
    except (ValueError, ValidationError):
        return None
    note.text = _STARTS.sub("", " ".join(note.text.split()))
    note.text = note.text[:1].upper() + note.text[1:]
    say = " ".join(note.say.split()).strip("\"' ")
    note.say = say if 0 < len(say) <= 220 and "?" not in say else ""
    note.folder = note.folder if note.folder in FOLDERS else "notes"
    return note


def read_lessons(raw: str, messages: Sequence[str]) -> list[Lesson]:
    """What is worth keeping from the form. A single bad entry does not spoil the others."""
    try:
        listed = json.loads(raw).get("learned") or []
    except (ValueError, AttributeError):
        return []
    kept: list[Lesson] = []
    for entry in listed[:AT_ONCE]:
        try:
            lesson = Lesson.model_validate(entry)
        except ValidationError:
            continue
        lesson.text = " ".join(lesson.text.split())
        lesson.folder = lesson.folder if lesson.folder in FOLDERS else "notes"
        if carried(lesson, messages):
            kept.append(lesson)
    return kept
