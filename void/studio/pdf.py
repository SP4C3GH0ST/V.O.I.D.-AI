"""A page as a PDF, printed by the browser that comes with Windows. Nothing is downloaded and no window opens."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_PLACES = (
    r"Microsoft\Edge\Application\msedge.exe",
    r"Google\Chrome\Application\chrome.exe",
    r"BraveSoftware\Brave-Browser\Application\brave.exe",
)


def browser() -> Path | None:
    for root in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base = os.environ.get(root)
        for place in _PLACES if base else ():
            if (found := Path(str(base)) / place).is_file():
                return found
    for name in ("chromium", "chromium-browser", "google-chrome", "msedge"):
        if where := shutil.which(name):
            return Path(where)
    return None


def build(page: str, *, timeout_s: float = 60.0) -> bytes:
    """Raises RuntimeError when this PC has no browser that can print, or it fails."""
    app = browser()
    if app is None:
        raise RuntimeError("no Edge or Chrome was found to make the PDF")
    # The browser may still hold a file of its profile for a moment after it has printed.
    with tempfile.TemporaryDirectory(prefix="void-pdf-", ignore_cleanup_errors=True) as folder:
        source, target = Path(folder) / "page.html", Path(folder) / "page.pdf"
        source.write_text(page, encoding="utf-8")
        command = [
            str(app), "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--disable-extensions",
            "--disable-background-networking", f"--user-data-dir={Path(folder) / 'profile'}", "--no-pdf-header-footer",
            f"--print-to-pdf={target}", source.as_uri(),
        ]  # fmt: skip
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        try:
            subprocess.run(  # noqa: S603
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=timeout_s,
                check=False,
                creationflags=flags,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("the browser took too long to make the PDF") from exc
        data = target.read_bytes() if target.is_file() else b""
    if not data.startswith(b"%PDF"):
        raise RuntimeError("the browser did not make a PDF")
    return data
