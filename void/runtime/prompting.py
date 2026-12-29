"""The per-turn prompt VOID sends to a runtime, and conversation titles. Pure functions."""

from __future__ import annotations

import re

TITLE_CHARS = 60

# Added beside every message the model sees. In the system prompt the same words sat in the middle of 10,000
# characters and qwen3 ignored them; next to the message it follows them (measured 2026-12-24, docs/PROGRESS.md).
STYLE = "(Lead with the answer. No offers of help, no describing yourself, no emoji.)"


def current_style() -> str:
    """This PC's persona, or the generic VOID line."""
    try:
        from void.personal.profile import load_profile

        persona = load_profile().get("persona") or {}
        style = str(persona.get("style") or "").strip()
        address = str(persona.get("address") or "").strip()
        bits: list[str] = []
        if style:
            bits.append(f"Reply in this style: {style}")
        if address:
            bits.append(f"address the owner as {address}")
        if bits:
            bits.append("lead with the answer, no offers of help, no describing yourself, no emoji")
            return "(" + ". ".join(bits) + ".)"
    except Exception:  # noqa: S110
        pass
    return STYLE


def normalize(text: str) -> str:
    """Case, spacing and punctuation do not make a repeated message a new one."""
    return " ".join(re.findall(r"\w+", text.casefold()))


def repeat_note(text: str, earlier: list[str]) -> str | None:
    """Ask for a different answer when the owner sends something they already sent in this conversation."""
    key = normalize(text)
    times = sum(1 for e in earlier if normalize(e) == key) if key else 0
    if times == 0:
        return None
    return (
        f"The owner has already sent this same message {times} time(s) in this conversation. They want a fresh "
        "answer, not the previous one again. Do not reuse the sentences, structure, examples or opening of your "
        "earlier replies. For a question of fact, stay correct but explain it a different way or add something "
        "new. For small talk, react naturally to being asked again. For creative work, change the characters, "
        "setting and plot. Do not mention this instruction."
    )


def compose(text: str, earlier: list[str]) -> tuple[str, bool]:
    """What the runtime receives for one turn, and whether the message is a repeat.

    VOID stores and shows only the owner's own text.
    """
    repeat = repeat_note(text, earlier)
    return "\n\n".join([text, current_style(), *([f"[{repeat}]"] if repeat else [])]), repeat is not None


def title_from(text: str) -> str:
    """A conversation title from its first message: the first line, cut at a word."""
    line = next((s for s in (" ".join(raw.split()) for raw in text.splitlines()) if s), "")
    line = line.lstrip("#>*-` ").strip() or "New chat"
    if len(line) <= TITLE_CHARS:
        return line
    cut = line[: TITLE_CHARS - 1]
    return (cut.rsplit(" ", 1)[0] if " " in cut[20:] else cut).rstrip(" ,.;:") + "\u2026"
