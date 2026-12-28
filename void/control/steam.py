"""Open a Steam store page inside the Steam client, not in the browser."""

from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path

from void.control import cursor, desktop


class SteamError(RuntimeError):
    """Safe to show the owner."""


def open_store_page(query: str) -> str:
    """Find the game and open its store page in the Steam app. Returns what the Steam window shows."""
    query = " ".join(query.split())
    if not query:
        raise SteamError("say which Steam page to open")
    app_id, name = _find(query)
    exe = Path(r"C:\Program Files (x86)\Steam\steam.exe")
    if not exe.is_file():
        raise SteamError("Steam is not installed")
    os.startfile(f"steam://url/StoreAppPage/{app_id}")  # type: ignore[attr-defined]
    # The Steam window title stays "Steam". The store page is confirmed from the text inside the window.
    needle = name.lower()
    deadline = time.monotonic() + 14
    seen = ""
    while time.monotonic() < deadline:
        time.sleep(0.7)
        try:
            seen = desktop.look("Steam")
        except desktop.DesktopError:
            continue
        if needle in seen.lower():
            cursor.point_at_window("Steam")
            return f"Steam is showing the store page for {name}."
    raise SteamError(
        f"Asked Steam to open {name}, but the Steam window does not show that page yet."
        + (f" Window text starts: {seen[:180]}" if seen else "")
    )


def _find(query: str) -> tuple[int, str]:
    url = "https://store.steampowered.com/api/storesearch/?" + urllib.parse.urlencode(
        {"term": query, "cc": "IN", "l": "english"}
    )
    try:
        with urllib.request.urlopen(url, timeout=12) as response:  # noqa: S310
            data = json.loads(response.read().decode("utf-8", "replace"))
    except OSError as e:
        raise SteamError("Steam store search did not answer") from e
    items = data.get("items") or []
    if not items:
        raise SteamError(f"Steam has no store result for {query}")
    best = items[0]
    return int(best["id"]), str(best.get("name") or query)
