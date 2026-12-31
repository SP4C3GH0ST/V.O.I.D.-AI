"""Put each memory in a folder from its own words. VOID can add a new folder when none fit."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

from void.personal.profile import personal_words

FOLDERS = (
    "persona",
    "displays",
    "music",
    "lighting",
    "voice",
    "safety",
    "learning",
    "apps",
    "tasks",
    "notes",
)
_CATCH_ALL = {"", "global", "memory", "routine", "notes", "tasks"}
_NAME = re.compile(r"^[a-z][a-z0-9_]{1,31}$")

_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("persona", re.compile(r"\b(jarvis|sir|tony stark|persona|speak like|call me)\b", re.I)),
    ("displays", re.compile(r"\b(monitor|display|ultrawide|brightness|tv)\b", re.I)),
    ("music", re.compile(r"\b(youtube music|music app|song|playback|tab)\b", re.I)),
    ("lighting", re.compile(r"\b(lighting|dynamic theme|warm light|cool light)\b", re.I)),
    ("voice", re.compile(r"\b(voice|speech|mishear|feedback loop|owner'?s voice|vocal)\b", re.I)),
    (
        "safety",
        re.compile(r"\b(database|program files|admin confirmation|move safe|critical|assess)\b", re.I),
    ),
    ("learning", re.compile(r"\b(learn|retrain|memory|speech correction|truth|tool results)\b", re.I)),
    ("apps", re.compile(r"\b(chatgpt|audacity|steam|notepad|project)\b", re.I)),
    ("tasks", re.compile(r"\b(routine|workflow|preference|revert|volume|microphone)\b", re.I)),
)


def _names_one(text: str, words: list[str]) -> bool:
    return any(re.search(rf"\b{re.escape(word)}\b", text, re.I) for word in words)


def folder_for(content: str, *, kind: str = "", scope: str = "") -> str:
    """Choose a folder. An already specific scope is kept. Otherwise classify from the text."""
    current = (scope or "").strip().lower()
    if current and current not in _CATCH_ALL and current != "memory":
        return current[:128]
    text = f"{content} {kind} {scope}"
    own = personal_words()
    for name, pattern in _RULES:
        if pattern.search(text) or _names_one(text, own.get(name, [])):
            return name
    kind_name = (kind or "").strip().lower()
    if kind_name in {"preference", "decision", "note", "fact", "routine"}:
        return "tasks" if kind_name in {"preference", "routine"} else "notes"
    return "notes"


def classify_memory(content: str, *, kind: str = "", scope: str = "", use_model: bool = False) -> str:
    """Regex first. If that only finds a catch-all, ask the local model for a folder."""
    folder = folder_for(content, kind=kind, scope=scope)
    current = (scope or "").strip().lower()
    if not use_model:
        return folder
    if current and current not in _CATCH_ALL:
        return folder
    if folder not in {"notes", "tasks"}:
        return folder
    guessed = llm_folder(content)
    return guessed or folder


def llm_folder(content: str) -> str | None:
    """Ask the local model which folder fits. None means keep the regex result."""
    text = (content or "").strip()
    if not text:
        return None
    prompt = (
        "Classify this VOID memory into one folder. "
        "Use one of: persona, displays, music, lighting, voice, safety, learning, apps, tasks, notes. "
        "If none fit, invent one short lowercase folder name of letters and underscores. "
        "Reply with the folder name only.\n\n"
        f"Memory: {text[:800]}"
    )
    try:
        from void.settings import get_settings

        model = get_settings().default_model.split("/", 1)[-1]
        # Only a model that is loaded, and with the window it has: anything else would load it anew, for one word.
        with urllib.request.urlopen("http://127.0.0.1:11434/api/ps", timeout=3) as resp:
            loaded = json.loads(resp.read().decode("utf-8")).get("models") or []
        window = next((int(m.get("context_length") or 0) for m in loaded if m.get("name") == model), 0)
        if not window:
            return None
        ask = {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "think": False,
            "keep_alive": "24h",
            "options": {"num_ctx": window, "num_predict": 16, "temperature": 0},
        }
        body = json.dumps(ask).encode("utf-8")
        req = urllib.request.Request(
            "http://127.0.0.1:11434/api/generate",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=12) as resp:  # noqa: S310 - fixed local address
            data = json.loads(resp.read().decode("utf-8"))
    except (OSError, TimeoutError, urllib.error.URLError, json.JSONDecodeError, ValueError):
        return None
    raw = str(data.get("response") or "").strip().splitlines()
    name = re.sub(r"[^a-z0-9_]+", "", (raw[0] if raw else "").casefold().replace(" ", "_").replace("-", "_"))
    if name in FOLDERS or _NAME.match(name):
        return name
    return None
