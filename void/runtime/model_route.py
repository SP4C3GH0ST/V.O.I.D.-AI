"""Pick the local model for Auto: chat stays on Gemma, coding and pages use the strongest installed coder."""

from __future__ import annotations

from collections.abc import Iterable

AUTO = "auto"
CHAT_MODELS = ("ollama/gemma4:12b", "ollama/qwen3:8b")
CODE_MODELS = ("ollama/gpt-oss:20b", "ollama/qwen3:14b", "ollama/qwen3:8b", "ollama/gemma4:12b")


def is_auto(model: str | None) -> bool:
    if not model:
        return False
    name = model.removeprefix("ollama/").strip().lower()
    return name == AUTO


def _first(candidates: tuple[str, ...], installed: set[str]) -> str | None:
    for name in candidates:
        if name in installed:
            return name
    return None


def pick_model(
    asked: str,
    installed: Iterable[str],
    *,
    spoken: bool = False,
    code: bool = False,
    loaded: Iterable[str] = (),
) -> str:
    """Best installed model for this turn. Spoken turns stay on the chat model.

    A coder that is loaded already is taken first: reading another one from the disk can take minutes, and the
    pages and scripts they write are of the same quality.
    """
    have = {m if m.startswith("ollama/") else f"ollama/{m}" for m in installed}
    if spoken or not code:
        return _first(CHAT_MODELS, have) or next(iter(have), "ollama/gemma4:12b")
    ready = have & {m if m.startswith("ollama/") else f"ollama/{m}" for m in loaded}
    return (
        _first(CODE_MODELS, ready)
        or _first(CODE_MODELS, have)
        or _first(CHAT_MODELS, have)
        or "ollama/gemma4:12b"
    )


def wants_code_model(asked: str) -> bool:
    from void.runtime.file_intent import requested_file_tools, wants_page

    return wants_page(asked) or bool(requested_file_tools(asked))
