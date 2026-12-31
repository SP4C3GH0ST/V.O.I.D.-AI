"""What V.O.I.D. keeps about its owner: only what they said themselves, once, and never something private."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from void.domain.models import MemoryItem, MemoryKind, MemoryPrivacy
from void.persistence.memory_repo import says_the_same
from void.runtime import learning
from void.runtime.learning import Lesson, Turn, carried, is_a_note, read_lessons, read_note
from void.runtime.ops import LEARNED, fitting, memory_label


@pytest.mark.parametrize(
    "said",
    [
        "Remember that I like that if you use the existing open tabs instead of opening new tabs",
        "please note that the big printer is the Canon",
        "from now on keep your answers short",
        "Save this in your memory: my sister is called Maya",
        "don't forget that I hate phone calls",
        "keep in mind I use the word sprint for two weeks",
        "Remember I hate calls, and what is two plus two?",
    ],
)
def test_a_wish_to_remember_is_understood(said: str) -> None:
    assert is_a_note(said)


@pytest.mark.parametrize(
    "said",
    [
        "do you remember my sister's name?",
        "What do you remember about me",
        "I don't remember where I put it",
        "remember when we met?",
        "remember my birthday?",
        "remind me to remember the milk at five",
        "note this in Notepad",
        "write that down in a Word document and note that it is a draft",
        "delete everything you remember from your memory",
        "open Spotify",
    ],
)
def test_a_question_a_reminder_or_a_file_is_no_note(said: str) -> None:
    assert not is_a_note(said)


def test_a_note_is_read_from_the_form() -> None:
    form = {
        "text": "V.O.I.D. remembers that the owner's  sister is Maya.",
        "kind": "fact",
        "folder": "made up",
        "say": "Shall I?",
    }
    note = read_note(json.dumps(form))
    assert note is not None
    assert (note.text, note.folder, note.say, note.more) == (
        "The owner's sister is Maya.",
        "notes",
        "",
        False,
    )
    assert read_note("no json") is None and read_note('{"text": ""}') is None


SAID = [
    "I moved to Bergen last month, so use that for the weather",
    "and I'm studying architecture by the way",
]


def _lesson(text: str, words: str, **more: object) -> Lesson:
    return Lesson.model_validate({"text": text, "words": words, **more})


def test_only_what_the_owner_said_is_learned() -> None:
    assert carried(_lesson("The owner lives in Bergen.", "I moved to Bergen last month"), SAID)
    assert carried(_lesson("The owner studies architecture.", "I'm studying architecture"), SAID)
    invented = _lesson("The owner lives in Bergen with Anna.", "I moved to Bergen last month")
    assert not carried(invented, SAID), "a name nobody said"
    assert not carried(_lesson("The owner has 3 cats.", "I moved to Bergen last month"), SAID), (
        "a made-up number"
    )
    assert not carried(_lesson("The owner likes jazz.", "I like jazz a lot"), SAID), "a made-up quote"
    assert not carried(
        _lesson("The owner asked for the weather in Bergen.", "I moved to Bergen last month"), SAID
    )


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("The owner has diabetes.", "I have got diabetes since school"),
        ("The owner's password is known.", "my password = hunter22secret for the site"),
        ("The owner is tired today.", "I am so very tired today"),
    ],
)
def test_private_and_passing_things_are_not_learned(text: str, words: str) -> None:
    assert not carried(_lesson(text, words), [words])
    assert not carried(
        _lesson("The owner likes tea.", "I like tea a lot", private=True), ["I like tea a lot"]
    )


def test_a_bad_entry_does_not_spoil_the_others() -> None:
    good = {
        "text": "The owner lives in Bergen.",
        "words": SAID[0],
        "kind": "fact",
        "folder": "notes",
        "replaces": 1,
    }
    raw = json.dumps({"learned": [{"text": 5}, {"text": "x", "words": ""}, good]})
    assert [(x.text, x.replaces) for x in read_lessons(raw, SAID)] == [("The owner lives in Bergen.", 1)]
    assert read_lessons("[]", SAID) == [] and read_lessons("", SAID) == []


def test_the_prompt_tells_who_said_what() -> None:
    text = learning.learn_prompt(
        [Turn("I like tea"), Turn("Noted. " * 100, mine=True)], ["The owner likes milk."]
    )
    assert "Owner: I like tea" in text and "1. The owner likes milk." in text
    assert len(next(line for line in text.splitlines() if line.startswith("V.O.I.D.: "))) < 220


@pytest.mark.parametrize(
    ("old", "new", "kept"),
    [
        ("The owner likes tea.", "The owner likes tea", "new"),
        ("I like green tea", "I like green tea with lemon", "new"),
        ("I like green tea with lemon", "I like green tea", "old"),
        ("I like green tea with lemon", "I do not like green tea", "new"),
        ("The owner's sister was born on 5 May", "The owner's brother was born on 5 May", None),
        ("The owner likes tea", "The owner has a dog", None),
        ("Dentist at 5", "Dentist at 6", None),
        ("Open Spotify", "When I say party, open Spotify, dim the lights and close every window", None),
    ],
)
def test_the_same_thing_is_kept_once(old: str, new: str, kept: str | None) -> None:
    assert says_the_same(old, new) == {"old": old, "new": new, None: None}[kept]


def _memory(text: str, kind: MemoryKind = MemoryKind.FACT, scope: str = "notes") -> MemoryItem:
    now = datetime.now(UTC)
    return MemoryItem(
        id=uuid4(), principal_id="owner", scope=scope, kind=kind, content=text, source="chat",
        privacy=MemoryPrivacy.PRIVATE, created_at=now, updated_at=now,
    )  # fmt: skip


def test_a_full_memory_still_leaves_room_for_the_question() -> None:
    few = [_memory("The owner likes tea."), _memory("  ")]
    assert fitting(few, "anything") == few[:1]
    wish = _memory("Answers are short.", MemoryKind.PREFERENCE)
    trip = _memory("The ferry to Bastia leaves at nine.")
    many = [*(_memory(f"Fact number {n} about something else entirely.") for n in range(300)), wish, trip]
    kept = fitting(many, "when does the ferry leave?", room=1_000)
    assert wish in kept and trip in kept and many[0] in kept and many[250] not in kept
    assert sum(len(m.content) for m in kept) <= 1_000
    assert kept == [m for m in many if m in kept], "in the order they had"


def test_the_tag_says_memory_once() -> None:
    assert memory_label("memory") == "MEMORY UPDATED"
    assert memory_label("workflow") == "WORKFLOW MEMORY UPDATED"
    assert memory_label("memory", learned=True) == "MEMORY LEARNED" and LEARNED == "learned"
