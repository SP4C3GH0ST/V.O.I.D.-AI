"""This PC's personal VOID profile: persona, apps, monitors, speech hints, keep-open windows."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from void.personal.models import discover, save_models

_CACHE: dict[str, Any] | None = None


def personal_dir() -> Path:
    override = os.environ.get("VOID_PERSONAL_DIR")
    folder = (
        Path(override)
        if override
        else (Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "VOID" / "personal")
    )
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "scripts").mkdir(parents=True, exist_ok=True)
    return folder


def profile_path() -> Path:
    return personal_dir() / "profile.json"


def _blank() -> dict[str, Any]:
    return {
        "persona": {
            "style": "",
            "address": "",
            "voice": "",
        },
        "speech_hints": [],
        "lighting": {"app": "", "aliases": []},
        "music": {"app": "", "aliases": []},
        "tile_app": {"app": "", "aliases": [], "heard_as": []},
        "monitor_aliases": {},
        "keep_open": [],
        "instructions": [],
    }


def load_profile() -> dict[str, Any]:
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    path = profile_path()
    data = _blank()
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                data.update(raw)
        except (OSError, json.JSONDecodeError):
            pass
    _CACHE = data
    return data


def save_profile(data: dict[str, Any]) -> dict[str, Any]:
    global _CACHE
    merged = _blank()
    merged.update(data)
    profile_path().write_text(json.dumps(merged, indent=2), encoding="utf-8")
    _CACHE = merged
    return merged


def clear_cache() -> None:
    global _CACHE
    _CACHE = None


def lighting_app() -> str:
    return str((load_profile().get("lighting") or {}).get("app") or "").strip()


def music_app() -> str:
    return str((load_profile().get("music") or {}).get("app") or "").strip()


def tile_app() -> str:
    """The button-board app on this PC, if the owner uses one. "Tile" asks mean that app."""
    return str((load_profile().get("tile_app") or {}).get("app") or "").strip()


def app_names(*sections: str) -> list[str]:
    """This PC's own app names and what the owner also calls them, from the named profile sections."""
    found: list[str] = []
    for section in sections:
        block = load_profile().get(section) or {}
        for name in (block.get("app"), *(block.get("aliases") or [])):
            text = str(name or "").strip()
            if text and text not in found:
                found.append(text)
    return found


def names_own_app(text: str, *sections: str, nicknames: bool = True) -> bool:
    """True when the words name one of those apps. Speech may join or split the words of a name."""
    if nicknames:
        own = app_names(*sections)
    else:
        own = [name for section in sections for name in app_names(section)[:1]]
    names = "|".join(r"\s*".join(map(re.escape, name.split())) for name in own)
    return bool(names and re.search(rf"\b(?:{names})\b", text or "", re.I))


def _misheard(section: str) -> list[str]:
    """What speech recognition writes for the app. It fixes the name, and never picks tools by itself."""
    return [
        str(x).strip() for x in (load_profile().get(section) or {}).get("heard_as") or [] if str(x).strip()
    ]


def meant_app(compact: str) -> str | None:
    """The app an alias stands for. `compact` is lowercase letters and digits only."""
    for section in ("lighting", "tile_app"):
        for name in app_names(section) + _misheard(section):
            if re.sub(r"[^a-z0-9]", "", name.lower()) == compact:
                return app_names(section)[0]
    return None


def heard_fixes() -> list[tuple[re.Pattern[str], str]]:
    """Misheard spellings of the tile app, with the name the owner meant."""
    names = app_names("tile_app")
    if not names:
        return []
    names += _misheard("tile_app")
    return [(re.compile(rf"\b{r'\s*'.join(map(re.escape, n.split()))}\b", re.I), names[0]) for n in names]


def monitor_aliases() -> dict[str, str]:
    raw = load_profile().get("monitor_aliases") or {}
    if not isinstance(raw, dict):
        return {}
    return {str(k).casefold(): str(v) for k, v in raw.items() if str(k).strip() and str(v).strip()}


def personal_words() -> dict[str, list[str]]:
    """Names from this PC's profile, grouped by the memory folder they belong to."""
    data = load_profile()

    def names(section: str) -> list[str]:
        block = data.get(section) or {}
        return [str(block.get("app") or ""), *(str(x) for x in block.get("aliases") or [])]

    # A monitor's full name has a space in it; "main" or "second" alone says nothing about screens.
    screens = [name for name in monitor_aliases() if " " in name]
    groups = {
        "displays": screens + [name.split()[0] for name in screens],
        "music": names("music"),
        "lighting": names("lighting"),
        "apps": [str(x) for x in data.get("keep_open") or []] + names("tile_app"),
    }
    return {folder: [w.strip() for w in words if w.strip()] for folder, words in groups.items()}


def speech_hints() -> list[str]:
    hints = load_profile().get("speech_hints") or []
    return [str(x).strip() for x in hints if str(x).strip()]


def prompt_overlay() -> str:
    data = load_profile()
    lines: list[str] = []
    persona = data.get("persona") or {}
    style = str(persona.get("style") or "").strip()
    address = str(persona.get("address") or "").strip()
    if style:
        lines.append(f"Speak in this style: {style}.")
    if address:
        lines.append(f"Address the owner as {address} when it fits.")
    lighting = lighting_app()
    if lighting:
        aliases = ", ".join(str(x) for x in (data.get("lighting") or {}).get("aliases") or [])
        extra = f" Also treat these names as that app: {aliases}." if aliases else ""
        lines.append(
            f"The lighting app on this PC is {lighting}.{extra} "
            "Use set_lighting for lighting. Confirm only from that app's report."
        )
    music = music_app()
    if music:
        lines.append(f"The preferred music app on this PC is {music}.")
    screens = monitor_aliases()
    if screens:
        named = "; ".join(f"{k} = {v}" for k, v in screens.items())
        lines.append(f"Monitor names on this PC: {named}. Change only the named screen.")
    keep = [str(x) for x in (data.get("keep_open") or []) if str(x).strip()]
    if keep:
        lines.append("After a task, leave these open: " + ", ".join(keep) + ".")
    for item in data.get("instructions") or []:
        text = str(item).strip()
        if text:
            lines.append(text)
    if not lines:
        return ""
    return "# This PC\n" + "\n".join(f"- {line}" for line in lines)


def ensure_seeded() -> dict[str, Any]:
    """Create this PC's personal files once. Later boots reuse them."""
    clear_cache()
    path = profile_path()
    from void.personal.models import models_path

    if not models_path().is_file():
        guessed = discover()
        save_models({k: v for k, v in guessed.items() if v})
    (personal_dir() / "adapters").mkdir(parents=True, exist_ok=True)
    if path.is_file():
        return load_profile()
    data = _blank()
    data.update(_inspect_this_pc())
    return save_profile(data)


def _inspect_this_pc() -> dict[str, Any]:
    found: dict[str, Any] = {}
    aliases: dict[str, str] = {}
    try:
        from void.control.peripherals import list_monitors

        screens = list_monitors()
    except Exception:
        screens = []
    portraits = [m for m in screens if m.portrait]
    primary = next((m for m in screens if m.primary), None)
    sides = [m for m in screens if not m.primary and not m.portrait]
    if primary:
        aliases["primary"] = primary.hardware_id
        aliases["main"] = primary.hardware_id
        aliases[primary.name] = primary.hardware_id
        if primary.width >= 3000:
            aliases["ultrawide"] = primary.hardware_id
    if len(portraits) == 1:
        aliases["second"] = portraits[0].hardware_id
        aliases["vertical"] = portraits[0].hardware_id
        aliases[portraits[0].name] = portraits[0].hardware_id
    if len(sides) == 1:
        aliases["tv"] = sides[0].hardware_id
        aliases["third"] = sides[0].hardware_id
        aliases[sides[0].name] = sides[0].hardware_id
    if aliases:
        found["monitor_aliases"] = aliases

    installed = _installed_names()
    lighting = _first_installed(installed, ("OpenRGB", "SignalRgb", "Armoury Crate"))
    if lighting:
        found["lighting"] = {
            "app": lighting,
            "aliases": [],
        }
        found.setdefault("instructions", []).append(
            f"{lighting} is the lighting app on this PC. Warm or cool lighting uses that app, not a video site."
        )
    music = _first_installed(installed, ("YouTube Music", "Spotify", "Apple Music"))
    if music:
        found["music"] = {"app": music, "aliases": ["yt music"] if "youtube" in music.casefold() else []}

    policy = _window_policy()
    keep = [str(x) for x in (policy.get("keep_open") or []) if str(x).strip()]
    if keep:
        found["keep_open"] = keep

    # Hints name only what this PC has. The owner's own topics are added to profile.json, never here.
    hints = [f"Open {music}."] if music else []
    if lighting:
        hints.append(f"Set {lighting} lighting.")
    if hints:
        found["speech_hints"] = hints
    return found


_ADDRESS = re.compile(
    r"(?:^|\b(?:please|to|can|you|could|should|will|just|always|and|now|on|sir|void)[\s,]+)"
    r"(?:call|address)\s+me\s+(?:as\s+)?(?P<name>[^.,;!?\n]+)|"
    r"\brefer\s+to\s+me\s+as\s+(?P<refer>[^.,;!?\n]+)|"
    r"\b(?:owner|user)\b.{0,30}\b(?:called|addressed\s+as|addressed)\s+(?P<passive>[^.,;!?\n]+)|"
    r"\baddress(?:ed)?\s+(?:the\s+owner|them)\s+as\s+(?P<owner>[^.,;!?\n]+)",
    re.IGNORECASE,
)
_OWN_NAME = re.compile(
    r"\b(?:my\s+name\s+is|the\s+owner'?s\s+name\s+is)\s+(?P<name>[^.,;!?\n]+)", re.IGNORECASE
)
_NO_ADDRESS = re.compile(
    r"\b(?:stop|quit)\s+(?:calling|addressing)\s+me\b|\b(?:don'?t|do\s+not|never)\s+(?:call|address)\s+me\s+(?:as\s+)?"
    r"(?P<what>\w+)",
    re.IGNORECASE,
)
# "Call me later" is about a phone, not about a name.
_NOT_A_NAME = {
    "a", "about", "after", "again", "an", "anything", "at", "back", "before", "by", "crazy", "for", "from", "how",
    "if", "in", "it", "later", "maybe", "on", "once", "out", "over", "please", "soon", "that", "the", "this", "to",
    "today", "tomorrow", "tonight", "up", "what", "whatever", "when", "whenever", "with", "you",
}  # fmt: skip


def address() -> str:
    """How the owner wants to be addressed: the title they asked for, else their name, else nothing."""
    persona = load_profile().get("persona") or {}
    return str(persona.get("address") or persona.get("name") or "").strip()


def _as_name(raw: str) -> str:
    said = re.sub(
        r"\s+(?:from\s+now\s+on|from\s+here\s+on|always|please|instead|now|again|every\s+time|when(?:ever)?\b.*)$",
        "",
        " ".join(raw.split()),
        flags=re.IGNORECASE,
    ).strip(" \"'")
    words = said.split()
    if not 1 <= len(words) <= 3 or len(said) > 30 or words[0].casefold() in _NOT_A_NAME:
        return ""
    return said if all(re.fullmatch(r"[^\W\d_][\w'.-]*", w) for w in words) else ""


def learn_address(text: str) -> str | None:
    """Take up "call me boss" at once. The new form, "" when it was taken back, None when nothing was said."""
    if len(text) > 400 or re.match(r"^\W*(?:why|do|did|what|who|how|when)\b", text, re.IGNORECASE):
        return None
    data = load_profile()
    persona = dict(data.get("persona") or {})
    refused = _NO_ADDRESS.search(text)
    if refused:
        what = str(refused.group("what") or "").casefold()
        current = str(persona.get("address") or "")
        if not current or (what and what != current.split()[0].casefold()):
            return None
        persona["address"] = ""
    elif match := _ADDRESS.search(text):
        name = _as_name(next(g for g in match.groups() if g))
        if not name:
            return None
        persona["address"] = name.casefold() if name.casefold() in {"sir", "boss", "chief", "ma'am"} else name
    elif match := _OWN_NAME.search(text):
        name = _as_name(match.group("name"))
        if not name:
            return None
        persona["name"] = name
    else:
        return None
    if persona != data.get("persona"):
        data["persona"] = persona
        save_profile(data)
    if refused:
        return ""
    return str(persona["address"] if _ADDRESS.search(text) else persona["name"])


def seed_persona_from_memories(contents: list[str]) -> None:
    data = load_profile()
    persona = dict(data.get("persona") or {})
    blob = " ".join(contents).lower()
    changed = False
    if not persona.get("style") and "jarvis" in blob:
        persona["style"] = "JARVIS from Iron Man: composed, precise, dry wit, British butler-engineer"
        changed = True
    if not persona.get("voice") and persona.get("style"):
        persona["voice"] = "bm_george"
        changed = True
    if changed:
        data["persona"] = persona
        save_profile(data)
    if "address" not in persona or not persona["address"]:
        # Memories come newest first. Taken oldest first, what the owner said last wins.
        for content in reversed(contents):
            learn_address(content)
        if not address() and re_sir(blob):
            learn_address("call me sir")


def re_sir(blob: str) -> bool:
    return "call me sir" in blob or " as sir" in blob or blob.strip().startswith("sir")


def _installed_names() -> list[str]:
    try:
        from void.control.apps import installed

        return list(installed())
    except Exception:
        return []


def _first_installed(names: list[str], wanted: tuple[str, ...]) -> str:
    lower = {n.casefold(): n for n in names}
    for item in wanted:
        if item.casefold() in lower:
            return lower[item.casefold()]
    return ""


def _window_policy() -> dict[str, Any]:
    path = personal_dir().parent / "window-policy.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}
