"""Make Whisper output usable: fix known slips, snap short phrases, strip leftover TTS echo."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from void.personal.profile import heard_fixes
from void.voice.barge import without_echo

# Short utterances Whisper mangled in VOID voice tests / real use.
_DIRECT: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^\s*i('?ll| will)?\s+see\s+you[.!]?\s*$", re.I), "How are you?"),
    (re.compile(r"^\s*i\s+see\s+you[.!]?\s*$", re.I), "How are you?"),
    (re.compile(r"^\s*how\s+see\s+you[.!]?\s*$", re.I), "How are you?"),
    (re.compile(r"^\s*house\s+are\s+you[.!]?\s*$", re.I), "How are you?"),
    (re.compile(r"^\s*how\s+r\s+u[.!]?\s*$", re.I), "How are you?"),
    (re.compile(r"^\s*how\s+are\s+ya[.!]?\s*$", re.I), "How are you?"),
    (re.compile(r"^\s*how\s+r\s+you[.!]?\s*$", re.I), "How are you?"),
    (re.compile(r"^\s*hi[,.]?\s+i('?ll| will)?\s+see\s+you[.!]?\s*$", re.I), "Hi. How are you?"),
    (re.compile(r"^\s*hey[,.]?\s+i('?ll| will)?\s+see\s+you[.!]?\s*$", re.I), "Hey. How are you?"),
    (re.compile(r"^\s*hello[,.]?\s+i('?ll| will)?\s+see\s+you[.!]?\s*$", re.I), "Hello. How are you?"),
    (re.compile(r"\bi('?ll| will)\s+see\s+you\b", re.I), "how are you"),
    (re.compile(r"^\s*i\s+love\s+ya[.!]?\s*$", re.I), "I love you."),
    (re.compile(r"^\s*thank\s+ya[.!]?\s*$", re.I), "Thank you."),
    (re.compile(r"^\s*thanks?\s+a\s+lot[.!]?\s*$", re.I), "Thank you."),
    # The end of a talk, as Whisper writes it (measured 2026-12-30 with three voices).
    (
        re.compile(r"^\s*that(?:'?ll|\s+will)\s+be\s+(?:all'?s|old|awl|hall|oh)[.!]?\s*$", re.I),
        "That will be all.",
    ),
    (re.compile(r"\bshow\s+(?:me\s+)?(?:it\s+)?in\s+(?:the\s+)?folder\b", re.I), "show it in the folder"),
    (re.compile(r"^\s*open\s+(?:the\s+)?folder\b", re.I), "Show it in the folder."),
    (re.compile(r"^\s*reveal\s+(?:it|the\s+file)\b", re.I), "Show it in the folder."),
    # "at least" → "I think. students" / "I think students" (measured in VOID voice use).
    (re.compile(r"\bi\s+think\.?\s+students?\b", re.I), "at least"),
    (re.compile(r"\bi\s+think\.?\s+student\b", re.I), "at least"),
    (re.compile(r"\bat\s+last\b", re.I), "at least"),
    (re.compile(r"\bten\s+events?\b", re.I), "10 events"),
    (re.compile(r"\bsignificant\s+news\b", re.I), "significant news"),
    (re.compile(r"\btech\s+step\b", re.I), "next step"),
    (re.compile(r"\bagentic\s+a\.?\s*i\.?\b", re.I), "agentic AI"),
    (re.compile(r"\ba\.?\s*i\.?\s+agents?\b", re.I), "AI agents"),
    (re.compile(r"\bthree\s+a\.?\s*i\.?\s+agents?\b", re.I), "three AI agents"),
    (re.compile(r"\bf\s*1\b", re.I), "F1"),
    (re.compile(r"\bformula\s+one\b", re.I), "Formula 1"),
    # Mic tests / false fragments while interrupting — drop, do not invent a "continue the story" intent.
    (re.compile(r"^\s*(one more\.?\s*)+(two more\.?\s*)+(thank you)?\.?\s*$", re.I), ""),
    (re.compile(r"\bjavis\b", re.I), "Jarvis"),
    (re.compile(r"\bopen the net\b", re.I), "open Chrome"),
    (re.compile(r"\btell me the poop\b", re.I), "tell me the scoop"),
)

# Canonical short phrases for fuzzy snap (owner intent, not prose).
_CANON = (
    "hi",
    "hello",
    "hey",
    "hi how are you",
    "hello how are you",
    "hey how are you",
    "how are you",
    "how are you doing",
    "i love you",
    "thank you",
    "thanks",
    "show it in the folder",
    "show me the folder",
    "open the folder",
    "stop",
    "wait",
    "enough",
    "cancel",
    "never mind",
    "no thanks",
    "no thank you",
    "go ahead",
    "continue",
    "yes",
    "no",
    "okay",
    "remember that",
    "allow and remember",
)

_PLAIN = re.compile(r"[^a-z0-9']+")
_REFUSES = re.compile(r"\b(?:no|not|never|don'?t|do not|won'?t|can'?t|isn'?t|without)\b")


def _plain(text: str) -> str:
    return _PLAIN.sub(" ", text.casefold()).strip()


def _ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def snap_phrase(text: str) -> str | None:
    """If a short transcript is almost a known phrase, return the canonical wording."""
    plain = _plain(text)
    if not plain or len(plain.split()) > 10:
        return None
    best: tuple[float, str] | None = None
    refuses = _REFUSES.search(plain) is not None
    for phrase in _CANON:
        # "No thanks" is close to "thanks" in letters and the opposite in meaning.
        if refuses != (_REFUSES.search(phrase) is not None):
            continue
        score = _ratio(plain, phrase)
        # "i'll see you" vs "how are you" is ~0.55 on words; also try letter-only.
        letters = _ratio(plain.replace(" ", ""), phrase.replace(" ", ""))
        score = max(score, letters * 0.98)
        if best is None or score > best[0]:
            best = (score, phrase)
    if best is None or best[0] < 0.78:
        # Special case: I'll see you ↔ how are you (common Whisper swap).
        if _ratio(plain.replace(" ", ""), "illseeyou") >= 0.82 or _ratio(plain, "i ll see you") >= 0.75:
            return "How are you?"
        if _ratio(plain.replace(" ", ""), "iseeyou") >= 0.85:
            return "How are you?"
        return None
    phrase = best[1]
    if phrase == "how are you":
        return "How are you?"
    if phrase.startswith("hi"):
        return "Hi. How are you?" if "how" in phrase else "Hi."
    if phrase.startswith("hello"):
        return "Hello. How are you?" if "how" in phrase else "Hello."
    if phrase.startswith("hey"):
        return "Hey. How are you?" if "how" in phrase else "Hey."
    if phrase == "i love you":
        return "I love you."
    if phrase in {"thank you", "thanks"}:
        return "Thank you."
    if phrase in {"no thanks", "no thank you"}:
        return "No, thank you."
    if "folder" in phrase:
        return "Show it in the folder."
    return (
        phrase[0].upper() + phrase[1:] + ("." if phrase not in {"yes", "no", "okay", "stop", "wait"} else "")
    )


def join_staccato(text: str) -> str:
    """Whisper often punctuates paused dictation as 'Can you tell me. All the. News.' — join those."""
    parts = re.split(r"(?<=\w)\.\s+(?=[A-Za-z])", text.strip())
    if len(parts) < 3:
        return text
    short = sum(1 for p in parts if len(p.split()) <= 5)
    if short * 2 < len(parts):
        return text
    # Keep a real sentence end on the last piece when it already has terminal punctuation.
    joined = " ".join(p.strip(" .") for p in parts if p.strip())
    if text.rstrip().endswith(("?", "!")):
        return joined.rstrip(". ") + text.rstrip()[-1]
    return joined


_COURTESY_SAID = re.compile(
    r"\b(welcome|pleasure|service|functioning|processors?|sir|madam|of course|maintaining|"
    r"monitoring|integrity|housekeeping|awaiting|instructions|workspace|environment|silence)\b",
    re.I,
)
_ECHO_ONLY = re.compile(
    r"^\s*(thanks?|thank you|thank you[,.]?\s*sir|you(?:'re| are) welcome|okay|ok|mm+hm+|uh+huh+)\s*[.!]?\s*$",
    re.I,
)


def repair_transcript(text: str, *, said: str = "", prior: str = "") -> str:
    """Fix Whisper slips, snap short phrases, and remove leftover TTS echo text."""
    fixed = (text or "").strip()
    if not fixed:
        return ""
    # Whisper repeats a prompt phrase when the mic only hears typing or silence.
    words = _plain(fixed).split()
    if len(words) >= 6 and len(set(words)) <= 2:
        return ""
    # "You can see it" repeated is the mic hearing a loop, not the owner.
    if len(words) >= 8:
        for size in range(1, 6):
            unit = words[:size]
            if len(words) % size == 0 and words == unit * (len(words) // size) and len(words) // size >= 3:
                return ""
    if said:
        fixed = without_echo(fixed, said).strip()
        if not fixed:
            return ""
        # VOID's own lines echo as "Thank you" / "okay" — drop when the last TTS looks like the source.
        plain = _plain(fixed)
        said_plain = _plain(said)
        said_words = said_plain.split()
        courtesy = bool(
            _COURTESY_SAID.search(said)
            or "thank" in said_plain
            or "welcome" in said_plain
            or "pleasure" in said_plain
            or ("sir" in said_plain and len(said_words) >= 8)
        )
        if _ECHO_ONLY.match(fixed) and courtesy:
            return ""
        if plain in {"thank you", "thanks", "thank you sir", "thanks sir"} and courtesy:
            return ""
        # Short leftover whose content words already appear in the spoken reply.
        long = [w for w in plain.split() if len(w) > 3]
        if long and len(long) <= 4 and said_words:
            if all(w in said_plain for w in long) and len(said_words) >= 6:
                return ""
    fixed = join_staccato(fixed)
    for pattern, repl in (*_DIRECT, *heard_fixes()):
        fixed = pattern.sub(repl, fixed)
    snapped = snap_phrase(fixed)
    if snapped:
        fixed = snapped
    # Greeting context: if prior was a hello and this looks like a mangled how-are-you, force it.
    if prior and _plain(prior) in {"hi", "hello", "hey", "hi how are you", "how are you"}:
        if snap_phrase(fixed) or _ratio(_plain(fixed).replace(" ", ""), "howareyou") >= 0.55:
            if len(_plain(fixed).split()) <= 5:
                maybe = snap_phrase(fixed) or snap_phrase("how are you")
                if maybe:
                    fixed = maybe
    return fixed.strip()
