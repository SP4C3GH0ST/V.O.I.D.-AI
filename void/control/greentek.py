"""Drive GREENTEK lighting from the live window. Config.json is a hint; the screen is the proof."""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
from pathlib import Path

from void.control import hands, ocr

# sceneId values from the Dynamic Theme scene list.
_THEMES = {
    0: "spring",
    1: "summer",
    2: "autumn",
    3: "winter",
}
# modeIndex from live clicks on this PC (Flutter UI; config often lags the highlight).
# 0 AmbientSync, 2 Game, 5 Dynamic Theme. Other values are filled from the screen, not guessed.
_TEMP = {0: "cool", 1: "warm"}
_SEASONS = ("spring", "summer", "autumn", "winter")
_MODE_LABELS = (
    ("dynamic theme", ("dynamic theme", "dynamic", "pyoamic")),
    ("static theme", ("static theme", "static")),
    ("ambient sync", ("ambientsync", "ambient")),
    ("game", ("game",)),
    ("white", ("white",)),
    ("movie", ("movie",)),
    ("music", ("music",)),
)


def _config() -> Path:
    return (
        Path(os.environ.get("APPDATA", ""))
        / "Zhongyuan Innovation Co., Ltd"
        / "GREENTEK"
        / "user"
        / "config.json"
    )


def _read() -> dict | None:
    path = _config()
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def current_theme() -> str | None:
    """The Dynamic Theme name GREENTEK last saved, or None if the file cannot be read."""
    data = _read()
    if data is None:
        return None
    try:
        scene = int(data.get("sceneId"))
    except (ValueError, TypeError):
        return None
    return _THEMES.get(scene)


def _shot() -> tuple[Path, list[ocr.OcrLine], int, int]:
    import base64

    from PIL import Image

    image, _note, width, height = hands.see("GREENTEK")
    raw = base64.b64decode(image)
    path = Path(tempfile.gettempdir()) / "void-greentek.jpg"
    path.write_bytes(raw)
    lines = ocr.read_lines(path)
    # Sidebar labels sit on a gray rail; crop it so AmbientSync artwork does not hide the words.
    try:
        im = Image.open(path)
        rail_w = max(140, int(im.width * 0.16))
        rail = im.crop((0, 0, rail_w, im.height))
        rail_path = Path(tempfile.gettempdir()) / "void-greentek-rail.jpg"
        rail.convert("RGB").save(rail_path, quality=90)
        seen = {(ln.text.casefold(), ln.y) for ln in lines}
        for ln in ocr.read_lines(rail_path):
            key = (ln.text.casefold(), ln.y)
            if key not in seen:
                lines.append(ln)
    except Exception:
        pass
    return path, lines, width, height


def _season_on_screen(lines: list[ocr.OcrLine]) -> str | None:
    found = [name for name in _SEASONS if ocr.find_label(lines, name)]
    if len(found) < 3:
        return None
    data = _read() or {}
    try:
        scene = _THEMES.get(int(data.get("sceneId")))
    except (TypeError, ValueError):
        scene = None
    return scene if scene in found else None


def live_status() -> str | None:
    """What GREENTEK is showing right now, from the window plus config."""
    try:
        _path, lines, _w, _h = _shot()
    except Exception:
        return status()
    data = _read() or {}
    try:
        temp = _TEMP.get(int(data.get("coolWarmIndexKey", -1)))
    except (TypeError, ValueError):
        temp = None
    season = _season_on_screen(lines)
    bits: list[str] = []
    if season:
        bits.append(f"theme {season}")
    elif ocr.find_label(lines, "dynamic theme", "dynamic", "pyoamic") and ocr.find_label(
        lines, "summer", "winter", "autumn", "spring"
    ):
        bits.append("dynamic theme")
    else:
        # Fall back to config only when the Dynamic Theme page is not on screen.
        cfg = status()
        if cfg:
            return cfg
        bits.append("greentek")
    if temp:
        bits.append(temp)
    return ", ".join(bits)


def status() -> str | None:
    """Config read-back. Prefer live_status() after a screenshot — modeIndex mapping is incomplete."""
    data = _read()
    if data is None:
        return None
    try:
        scene = int(data.get("sceneId"))
        mode = int(data.get("modeIndex"))
        temp = _TEMP.get(int(data.get("coolWarmIndexKey", -1)))
    except (ValueError, TypeError):
        return None
    theme = _THEMES.get(scene)
    # Confirmed on this PC: 0 AmbientSync, 2 Game, 5 Dynamic Theme.
    mode_name = {0: "ambient sync", 2: "game", 5: "dynamic theme"}.get(mode, f"mode {mode}")
    if mode_name == "dynamic theme" and theme:
        bits: list[str] = [f"theme {theme}"]
    elif mode_name == "dynamic theme":
        bits = ["dynamic theme"]
    else:
        bits = [f"mode {mode_name}"]
        if theme:
            bits.append(f"saved theme {theme}")
    if temp:
        bits.append(temp)
    return ", ".join(bits)


def wanted(asked: str) -> dict[str, str | None]:
    """What the owner's words ask GREENTEK to become."""
    text = asked.lower()
    season = next((name for name in _SEASONS if re.search(rf"\b{name}\b", text)), None)
    mode = None
    if re.search(r"\b(music\s+sync|sync(?:ing)?\s+(?:with\s+)?(?:the\s+)?music)\b", text):
        mode = "music"
    elif season or re.search(r"\bdynamic(\s+\w+){0,2}\s+themes?\b|\bdynamic\s+theme\b", text):
        mode = "dynamic theme"
    temp = "warm" if re.search(r"\bwarm\b", text) else "cool" if re.search(r"\bcool\b", text) else None
    return {"mode": mode, "season": season, "temp": temp}


# Sidebar rows on a 1280x720 GREENTEK capture — used when OCR misses a label.
_SIDEBAR_Y = {
    "ambient sync": 160,
    "game": 198,
    "dynamic theme": 246,
    "static theme": 290,
    "white": 334,
    "movie": 376,
    "music": 420,
}
_SEASON_XY = {
    "spring": (318, 230),
    "summer": (400, 230),
    "autumn": (526, 230),
    "winter": (654, 230),
}


def _click_label(lines: list[ocr.OcrLine], *needles: str, fallback: str | None = None) -> bool:
    hit = ocr.find_label(lines, *needles)
    if hit is not None:
        # Click the icon above a caption when the caption sits under a round button.
        y = max(8, hit.cy - (28 if hit.y > 180 and hit.x > 180 else 0))
        hands.click(min(hit.cx, 1200), y)
        time.sleep(0.85)
        return True
    key = (fallback or (needles[0] if needles else "")).casefold()
    if key in _SIDEBAR_Y:
        hands.click(72, _SIDEBAR_Y[key])
        time.sleep(0.85)
        return True
    if key in _SEASON_XY:
        x, y = _SEASON_XY[key]
        hands.click(x, y)
        time.sleep(0.85)
        return True
    return False


def apply(asked: str) -> str:
    """Open-window work: switch GREENTEK to the asked mode/season and report the live result."""
    want = wanted(asked)
    hands.yield_screen()
    _path, lines, _w, _h = _shot()
    if want["mode"] == "music":
        if not _click_label(lines, "music", fallback="music"):
            raise hands.HandsError("could not find Music on GREENTEK")
    else:
        if not _click_label(lines, "dynamic theme", "dynamic", "pyoamic", fallback="dynamic theme"):
            raise hands.HandsError("could not find Dynamic Theme on GREENTEK")
        _path, lines, _w, _h = _shot()
        season = want["season"]
        if season and not _click_label(lines, season, fallback=season):
            raise hands.HandsError(f"could not find {season} on GREENTEK Dynamic Theme")
    time.sleep(0.4)
    report = live_status() or status() or "unknown"
    want_season = want["season"]
    if want_season and f"theme {want_season}" not in (report or ""):
        # Config may lag; if the season label is on the Dynamic page, click once more.
        _path, lines, _w, _h = _shot()
        _click_label(lines, want_season, fallback=want_season)
        time.sleep(0.5)
        report = live_status() or status() or report
    return report
