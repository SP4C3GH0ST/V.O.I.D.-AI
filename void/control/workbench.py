"""VOID's own hands on this PC: run code it writes, run shell commands, download files, look at images.

Chat tools for the owner's turn only. Specialist agents never receive them. Child processes do not inherit
VOID secrets. Downloads follow the same public-HTTPS rules as the page reader.
"""

from __future__ import annotations

import base64
import io
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

from void.control.guard import refuse_if_unsafe
from void.control.web import WebToolError, pinned_client, validate_public_url

TIMEOUT_S = 180
OUT_CHARS = 6_000
MAX_DOWNLOAD = 40 * 1024 * 1024
MAX_CODE = 80_000
MAX_REDIRECTS = 5
_ENV_KEEP = (
    "PATH",
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "WINDIR",
    "TEMP",
    "TMP",
    "USERPROFILE",
    "APPDATA",
    "LOCALAPPDATA",
    "HOMEDRIVE",
    "HOMEPATH",
    "USERNAME",
    "COMPUTERNAME",
    "PATHEXT",
    "COMSPEC",
    "NUMBER_OF_PROCESSORS",
    "PROCESSOR_ARCHITECTURE",
)
_RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|$)", re.I)
_CREATE_NO_WINDOW = 0x08000000


class WorkbenchError(RuntimeError):
    """Safe to show the owner."""


def work_dir(workspace: Path) -> Path:
    folder = workspace / "work"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _env() -> dict[str, str]:
    """Only the variables a local command needs. Secrets and VOID_* never go to a child."""
    env = {key: os.environ[key] for key in _ENV_KEEP if key in os.environ}
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _powershell() -> str:
    root = os.environ.get("SYSTEMROOT", r"C:\Windows")
    path = Path(root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    if not path.is_file():
        raise WorkbenchError("PowerShell was not found")
    return str(path)


def _run(argv: list[str], cwd: Path, timeout_s: float) -> dict[str, object]:
    flags = _CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.Popen(  # noqa: S603
        argv,
        cwd=str(cwd),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=_env(),
        creationflags=flags,
    )
    try:
        out, err = proc.communicate(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            subprocess.run(  # noqa: S603
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],  # noqa: S607 - Windows' own tool
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        else:
            proc.kill()
        proc.communicate()
        return {"ok": False, "code": 124, "stdout": "", "stderr": f"timed out after {timeout_s:.0f}s"}
    return {
        "ok": proc.returncode == 0,
        "code": int(proc.returncode or 0),
        "stdout": (out or "")[-OUT_CHARS:],
        "stderr": (err or "")[-OUT_CHARS:],
    }


def _result(done: subprocess.CompletedProcess[str]) -> dict[str, object]:
    return {
        "ok": done.returncode == 0,
        "code": int(done.returncode),
        "stdout": (done.stdout or "")[-OUT_CHARS:],
        "stderr": (done.stderr or "")[-OUT_CHARS:],
    }


def run_python(
    workspace: Path, code: str, *, timeout_s: float = TIMEOUT_S, owner: str = "", read_others: bool = False
) -> dict[str, object]:
    """Run Python VOID wrote, with VOID's interpreter (Pillow and the standard library are installed)."""
    if not code.strip():
        raise WorkbenchError("no code to run")
    if len(code) > MAX_CODE:
        raise WorkbenchError("that code is too long to run")
    try:
        refuse_if_unsafe(code, owner=owner, read_others=read_others)
    except ValueError as e:
        raise WorkbenchError(str(e)) from e
    folder = work_dir(workspace)
    script = folder / f"step_{uuid.uuid4().hex[:8]}.py"
    script.write_text(code, encoding="utf-8")
    try:
        return _run([sys.executable, str(script)], folder, timeout_s)
    finally:
        script.unlink(missing_ok=True)


def run_shell(
    workspace: Path, command: str, *, timeout_s: float = TIMEOUT_S, owner: str = "", read_others: bool = False
) -> dict[str, object]:
    """Run a PowerShell command on this PC."""
    if not command.strip():
        raise WorkbenchError("no command to run")
    if len(command) > MAX_CODE:
        raise WorkbenchError("that command is too long to run")
    try:
        refuse_if_unsafe(command, owner=owner, read_others=read_others)
    except ValueError as e:
        raise WorkbenchError(str(e)) from e
    return _run(
        [_powershell(), "-NoProfile", "-NonInteractive", "-Command", command],
        work_dir(workspace),
        timeout_s,
    )


def _safe_name(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    if not cleaned or cleaned in {".", ".."} or _RESERVED.match(cleaned):
        return "download"
    return cleaned[:120]


def download(workspace: Path, url: str, name: str = "") -> Path:
    """Save a public HTTPS file into the work folder. Every redirect is re-checked."""
    try:
        current = validate_public_url(url)
    except WebToolError as e:
        raise WorkbenchError(str(e)) from e
    folder = work_dir(workspace) / "downloads"
    folder.mkdir(parents=True, exist_ok=True)
    headers = {"User-Agent": "VOID/1.0 public-file-download"}
    with pinned_client(timeout=30.0, headers=headers) as client:
        for _ in range(MAX_REDIRECTS + 1):
            with client.stream("GET", current) as response:
                if response.status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get("location")
                    if not location:
                        raise WorkbenchError("the site redirected without a new link")
                    try:
                        current = validate_public_url(urljoin(current, location))
                    except WebToolError as e:
                        raise WorkbenchError(str(e)) from e
                    continue
                if response.status_code >= 400:
                    raise WorkbenchError(f"the site answered {response.status_code} for that link")
                kind = response.headers.get("content-type", "").split(";")[0].strip()
                guess = _safe_name(name.strip() or Path(unquote(urlparse(current).path)).name or "download")
                if "." not in guess:
                    guess += {
                        "image/png": ".png",
                        "image/svg+xml": ".svg",
                        "image/jpeg": ".jpg",
                        "image/webp": ".webp",
                    }.get(kind, "")
                stem, suffix = Path(guess).stem or "download", Path(guess).suffix
                target = (folder / f"{stem}-{uuid.uuid4().hex[:8]}{suffix}").resolve()
                try:
                    target.relative_to(folder.resolve())
                except ValueError as e:
                    raise WorkbenchError("that file name is not allowed") from e
                size = 0
                with target.open("wb") as fh:
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > MAX_DOWNLOAD:
                            fh.close()
                            target.unlink(missing_ok=True)
                            raise WorkbenchError("that file is larger than 40 MB")
                        fh.write(chunk)
                if size == 0:
                    target.unlink(missing_ok=True)
                    raise WorkbenchError("the download was empty")
                return target
    raise WorkbenchError("too many redirects")


def resolve_image(workspace: Path, raw: str) -> Path:
    """An image VOID may look at: only under its work folder, never a saved screenshot."""
    if Path(raw).is_absolute() or raw.startswith(("\\\\", "//")) or ":" in raw:
        raise WorkbenchError("give a path under the work folder, not a full path")
    root = work_dir(workspace).resolve()
    try:
        resolved = (root / raw).resolve()
        resolved.relative_to(root)
    except (OSError, ValueError) as e:
        raise WorkbenchError("that image is outside VOID's work folder") from e
    return resolved


def look_at_image(path: Path, *, edge: int = 1024) -> tuple[str, str]:
    """Return the image as base64 PNG for the vision model, plus a one-line description of the file."""
    from PIL import Image

    if not path.is_file():
        raise WorkbenchError(f"{path.name} does not exist")
    if path.suffix.lower() == ".svg":
        raise WorkbenchError(
            "an SVG cannot be viewed directly. Convert it to PNG first (for example with run_python)."
        )
    with Image.open(path) as img:
        info = f"{path.name}: {img.width}x{img.height} {img.mode}"
        view = img.convert("RGBA")
        view.thumbnail((edge, edge))
        board = Image.new("RGBA", view.size, (60, 60, 60, 255))
        cell = 16
        tile = Image.new("RGBA", (cell, cell), (90, 90, 90, 255))
        for y in range(0, view.height, cell):
            for x in range((y // cell) % 2 * cell, view.width, cell * 2):
                board.paste(tile, (x, y))
        board.alpha_composite(view)
        buf = io.BytesIO()
        board.convert("RGB").save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii"), info
