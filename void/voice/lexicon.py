"""In-process speech lexicon: applies DB-backed corrections and learns from the owner.

Does not fine-tune Whisper weights — it grows a personal dictionary and prompt that make
recognition match how this owner actually speaks.
"""

from __future__ import annotations

import logging
import re
import threading
from difflib import SequenceMatcher

log = logging.getLogger("void.voice.lexicon")

_lock = threading.RLock()
# heard_plain -> (meant, hits)
_entries: dict[str, tuple[str, int]] = {}
_prompt_extra = ""

_CORRECTION = re.compile(
    r"(?:"
    r"(?:no[,.]?\s+)?(?:i\s+said|i\s+meant|what\s+i\s+said\s+was)\s+(.+?)\s*,?\s+"
    r"(?:not|instead\s+of)\s+(.+)"
    r"|"
    r"(?:you\s+heard|that\s+was)\s+(.+?)\s*,?\s+(?:i\s+meant|i\s+said)\s+(.+)"
    r"|"
    r"correction\s*:\s*(.+?)\s*(?:→|->|=|not)\s*(.+)"
    r")\s*[.!]?\s*$",
    re.I | re.DOTALL,
)


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9']+", " ", text.casefold()).strip()


def load(entries: list[tuple[str, str, int]] | list[tuple[str, str]]) -> None:
    """Replace the live map from DB rows."""
    with _lock:
        _entries.clear()
        for row in entries:
            heard, meant = row[0], row[1]
            hits = int(row[2]) if len(row) > 2 else 1
            key = _plain(heard)
            if key and meant.strip():
                _entries[key] = (meant.strip(), hits)
        _rebuild_prompt()
    log.info("speech lexicon loaded (%d corrections)", len(_entries))


def _rebuild_prompt() -> None:
    global _prompt_extra
    top = sorted(_entries.items(), key=lambda kv: -kv[1][1])[:20]
    if not top:
        _prompt_extra = ""
        return
    bits = [f'When you hear "{h}", write "{m}".' for h, (m, _) in top]
    _prompt_extra = " Owner speech map: " + " ".join(bits)


def prompt_addon() -> str:
    with _lock:
        return _prompt_extra


def apply(text: str) -> str:
    """Rewrite a transcript using learned heard→meant pairs (longest match first)."""
    if not text or not text.strip():
        return text
    with _lock:
        items = sorted(_entries.items(), key=lambda kv: -len(kv[0]))
    plain = _plain(text)
    for heard, (meant, _hits) in items:
        if not heard:
            continue
        # Whole utterance matches a known mishearing.
        if SequenceMatcher(None, plain, heard).ratio() >= 0.88:
            return meant
    out = text
    for heard, (meant, _hits) in items:
        if not heard or heard not in _plain(out):
            continue
        pattern = re.compile(re.escape(heard).replace(r"\ ", r"\s+"), re.I)
        if pattern.search(out):
            out = pattern.sub(meant, out, count=1)
    return out


_SPEECH_TEACH = re.compile(
    r"\b(misheard|mishear|you heard|i said|i meant|heard (me )?wrong|"
    r"speech (map|correction)|not what i said)\b|correction\s*:",
    re.I,
)


def owner_teaching_speech(text: str) -> bool:
    """True only when the owner is correcting what VOID heard, not what it said or saw."""
    raw = (text or "").strip()
    if not raw:
        return False
    if parse_correction(raw):
        return True
    return bool(_SPEECH_TEACH.search(raw))


def parse_correction(text: str) -> tuple[str, str] | None:
    """If the owner is teaching a mishearing, return (heard_wrong, meant)."""
    raw = (text or "").strip()
    if not raw:
        return None
    m = _CORRECTION.match(raw)
    if not m:
        return None
    g = [x for x in m.groups() if x]
    if len(g) < 2:
        return None
    # Patterns differ in order: (meant, heard) vs (heard, meant)
    a, b = g[0].strip(" .,;:!\"'"), g[1].strip(" .,;:!\"'")
    lower = raw.casefold()
    if "you heard" in lower or "that was" in lower:
        heard, meant = a, b
    elif "correction" in lower:
        heard, meant = a, b
    else:
        # "I said X not Y" → meant=X, heard=Y
        meant, heard = a, b
    if not heard or not meant or _plain(heard) == _plain(meant):
        return None
    return heard, meant


def note(heard: str, meant: str) -> None:
    """Optimistic in-memory update while DB write runs."""
    key = _plain(heard)
    if not key:
        return
    with _lock:
        prev = _entries.get(key)
        hits = (prev[1] + 1) if prev else 1
        _entries[key] = (meant.strip(), hits)
        _rebuild_prompt()
