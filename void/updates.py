"""New versions of V.O.I.D.: looks for them on its page on GitHub, tells the owner, and fetches one when asked.

Only what was signed with the key of V.O.I.D. is offered. Nothing is installed from here, and no tool of a model reaches
this. Only the buttons in the window do. What the owner chose is written to plan.json, and scripts/update.ps1 acts on it
once V.O.I.D. is closed. It leaves result.json behind.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urljoin, urlsplit

import httpx

from void.signing import statement, verify
from void.version import VERSION

log = logging.getLogger("void.updates")

REPO = "SP4C3GH0ST/V.O.I.D.-AI"
PAGE = f"https://api.github.com/repos/{REPO}/releases/latest"
KEY = bytes.fromhex("668caa37be943035571dd56c93beac485c312f1bae9d3a81b4dbb32565db37eb")
"""The public half of the key that signs every release (scripts/sign_release.py)."""
ROOT = Path(__file__).resolve().parent.parent
FIRST_LOOK_S = 60.0
"""The start of V.O.I.D. comes first."""
EVERY_S = 20 * 3600.0
"""So that a PC that is switched on at the same hour every day looks once a day."""
LATER_S = 24 * 3600.0
ROOM = 4 * 1024**3
"""The old version stays beside the new one until the new one is ready."""
LARGEST = 500 * 1024**2
NOTES = 4_000
SEAL = 4_000

When = Literal["now", "close", "later"]
_VERSION = re.compile(r"v?(\d{1,4})\.(\d{1,4})\.(\d{1,4})")
_DIGEST = re.compile(r"sha256:([0-9a-f]{64})")
_COMMIT = re.compile(r"[0-9a-f]{40}")
_SIGNATURE = re.compile(r"[0-9a-f]{128}")


class UpdateError(Exception):
    """What went wrong, in words for the owner."""


def parts(version: str) -> tuple[int, int, int] | None:
    found = _VERSION.fullmatch(version.strip())
    return (int(found[1]), int(found[2]), int(found[3])) if found else None


def newer(version: str, than: str) -> bool:
    a, b = parts(version), parts(than)
    return a is not None and b is not None and a > b


@dataclass(frozen=True)
class Release:
    version: str
    title: str
    notes: str
    page: str
    file: str
    """Where the setup program is. Empty when the release has none."""
    size: int
    sha256: str
    seal: str = ""
    """Where its signature is."""
    commit: str = ""
    """What it was made from. Known once the signature was checked."""


def read_release(data: object, downloads: str) -> Release | None:
    """What GitHub says about the newest release, or None when it is nothing for the owner."""
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    numbers = parts(str(data.get("tag_name", "")))
    if numbers is None:
        return None
    version = ".".join(map(str, numbers))
    file, size, sha256, seal = "", 0, "", ""
    for asset in data.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        address, length = str(asset.get("browser_download_url", "")), asset.get("size")
        if not address.startswith(downloads) or not isinstance(length, int):
            continue
        digest = _DIGEST.fullmatch(str(asset.get("digest", "")))
        if asset.get("name") == f"VOID-Setup-{version}.exe.sig":
            seal = address
        elif asset.get("name") == f"VOID-Setup-{version}.exe" and digest and 0 < length <= LARGEST:
            file, size, sha256 = address, length, digest[1]
    page = str(data.get("html_url", ""))
    return Release(
        version=version,
        title=str(data.get("name") or f"V.O.I.D. {version}")[:200],
        notes=str(data.get("body") or "").strip()[:NOTES],
        page=page
        if page.startswith(f"https://github.com/{REPO}/")
        else f"https://github.com/{REPO}/releases",
        file=file,
        size=size,
        sha256=sha256,
        seal=seal,
    )


def unseal(release: Release, seal: str, key: bytes) -> Release | None:
    """The release with its commit, or None when the signature is not for exactly this setup program."""
    try:
        said = json.loads(seal)
        commit, signature = str(said["commit"]), str(said["signature"])
    except (ValueError, KeyError, TypeError):
        return None
    if not _COMMIT.fullmatch(commit) or not _SIGNATURE.fullmatch(signature):
        return None
    text = statement(release.version, release.sha256, commit)
    return replace(release, commit=commit) if verify(key, text, bytes.fromhex(signature)) else None


def _read(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_text(json.dumps(data, indent=1), encoding="utf-8")
    os.replace(part, path)


def _changed_files(root: Path) -> bool:
    """Whether a copy that was fetched with Git holds work that is not committed."""
    try:
        ran = subprocess.run(
            ["git", "status", "--porcelain"],  # noqa: S607
            cwd=root,
            capture_output=True,
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as e:
        raise UpdateError("Git is not on this PC, and this copy of V.O.I.D. was fetched with it.") from e
    return ran.returncode != 0 or bool(ran.stdout.strip())


class Updates:
    def __init__(
        self,
        folder: Path,
        *,
        root: Path = ROOT,
        version: str = VERSION,
        page: str = PAGE,
        key: bytes | None = None,
        now: Callable[[], float] = time.time,
    ) -> None:
        self.folder, self.root, self.version, self.page = folder, root, version, page
        self._key = key or KEY
        self._now = now
        here = urlsplit(page)
        self._home = f"{here.scheme}://{here.netloc}"
        self._downloads = (
            f"https://github.com/{REPO}/releases/download/" if page == PAGE else f"{self._home}/"
        )
        kept = _read(folder / "state.json")
        self.look_daily = bool(kept.get("look", True))
        self.looked_at = float(kept.get("looked_at") or 0.0)
        self.later_until = float(kept.get("later_until") or 0.0)
        self.found: Release | None = None
        with contextlib.suppress(TypeError):
            self.found = Release(**kept["found"]) if kept.get("found") else None
        if self.found and not newer(self.found.version, version):
            self.found = None
        # "Now" was for the last time V.O.I.D. was open. After a fault the owner decides again.
        failed = self._result().get("ok") is False
        self.when: str = "close" if kept.get("when") == "close" and self.found and not failed else ""
        self.problem = ""
        self.looking = False
        self.done = 0
        self._task: asyncio.Task[None] | None = None
        if not self.when:
            self._forget_plan()

    @property
    def from_git(self) -> bool:
        return (self.root / ".git").exists()

    def _result(self) -> dict[str, Any]:
        return _read(self.folder / "result.json")

    def _setup(self, release: Release) -> Path:
        return self.folder / f"VOID-Setup-{release.version}.exe"

    def _keep(self) -> None:
        _write(
            self.folder / "state.json",
            {
                "look": self.look_daily,
                "looked_at": self.looked_at,
                "later_until": self.later_until,
                "when": self.when,
                "found": asdict(self.found) if self.found else None,
            },
        )

    def _forget_plan(self) -> None:
        for name in ("plan.json", "VOID-Setup-*.exe", "VOID-Setup-*.part"):
            for path in self.folder.glob(name):
                with contextlib.suppress(OSError):
                    path.unlink()

    @property
    def fetching(self) -> bool:
        return self._task is not None and not self._task.done()

    @property
    def ready(self) -> bool:
        plan = _read(self.folder / "plan.json")
        return bool(self.found and plan.get("version") == self.found.version)

    def status(self) -> dict[str, Any]:
        found = self.found
        if found is None:
            state = "current"
        elif self.ready:
            state = "ready"
        else:
            state = "fetching" if self.fetching else "available"
        last, told = self._result(), None
        if last:
            message = str(last.get("message", ""))[:600]
            told = {"version": str(last.get("version", "")), "ok": bool(last.get("ok")), "message": message}
        return {
            "version": self.version,
            "state": state,
            "when": self.when,
            # A fault while fetching is told at once, also when "later" was chosen before.
            "asks": found is not None and not self.when and self._now() >= self.later_until,
            "new_version": found.version if found else "",
            "title": found.title if found else "",
            "notes": found.notes if found else "",
            "page": found.page if found else f"https://github.com/{REPO}/releases",
            "done": self.done,
            "size": 0 if found is None or self.from_git else found.size,
            "looking": self.looking,
            "look_daily": self.look_daily,
            "looked_at": self.looked_at,
            "problem": self.problem,
            "last": told,
        }

    async def look(self) -> None:
        """Asks GitHub for the newest release. Sends nothing about this PC or its owner."""
        if self.looking:
            return
        self.looking, self.problem = True, ""
        try:
            async with httpx.AsyncClient(timeout=20.0, headers={"User-Agent": "VOID"}) as client:
                answer = await client.get(self.page, headers={"Accept": "application/vnd.github+json"})
            if answer.status_code == 404:  # There is no release yet.
                release = None
            else:
                answer.raise_for_status()
                release = read_release(answer.json(), self._downloads)
            if release and not (newer(release.version, self.version) and release.file):
                release = None
            if release:
                release = await self._signed(release)
        except (httpx.HTTPError, ValueError) as e:
            log.info("looking for updates: %r", e)
            raise UpdateError("GitHub could not be reached. Is this PC online?") from e
        finally:
            self.looking = False
        before, self.looked_at = self.found, self._now()
        if release != before:
            # Something else than what was decided about.
            if self.fetching:
                await self.cancel()
            self.found, self.when, self.later_until = release, "", 0.0
            self._forget_plan()
        self._keep()

    async def _signed(self, release: Release) -> Release | None:
        seal = b""
        if release.seal:
            async with httpx.AsyncClient(timeout=20.0, headers={"User-Agent": "VOID"}) as client:
                async with self._open(client, release.seal) as answer:
                    async for piece in answer.aiter_bytes():
                        seal += piece
                        if len(seal) > SEAL:
                            break
        signed = unseal(release, seal.decode("utf-8", "replace"), self._key)
        if signed is None:
            log.warning("release %s is not signed with the key of V.O.I.D.", release.version)
            self.problem = (
                f"GitHub names a version {release.version}, but it is not signed with the key of V.O.I.D., "
                "so it is not offered."
            )
        return signed

    async def choose(self, when: When) -> None:
        if self.found is None:
            raise UpdateError("There is no newer version.")
        if when == "later":
            await self.cancel()
            self.when, self.later_until = "", self._now() + LATER_S
            self._forget_plan()
            self._keep()
            return
        if await asyncio.to_thread(lambda: shutil.disk_usage(self.root).free) < ROOM:
            raise UpdateError(
                f"Drive {self.root.drive or self.root.anchor} needs 4 GB free for the update, because the old "
                "version is kept until the new one is ready."
            )
        if self.from_git and await asyncio.to_thread(_changed_files, self.root):
            raise UpdateError(
                "This copy of V.O.I.D. was fetched with Git and holds changes that are not committed. "
                "Commit them first."
            )
        self.problem, self.when = "", when
        self._keep()
        if self.ready:
            self._plan(self.found)
        elif not self.fetching:
            self._task = asyncio.create_task(self._fetch(self.found), name="fetch-update")

    def _plan(self, release: Release) -> None:
        _write(
            self.folder / "plan.json",
            {
                "version": release.version,
                "git": self.from_git,
                "file": "" if self.from_git else self._setup(release).name,
                "sha256": release.sha256,
                "commit": release.commit,
                "reopen": self.when == "now",
            },
        )

    async def _fetch(self, release: Release) -> None:
        self.done = 0
        try:
            if not self.from_git:
                await self._download(release)
            self._plan(release)
        except (httpx.HTTPError, OSError, UpdateError) as e:
            log.warning("fetching the update: %r", e)
            self.problem = str(e) if isinstance(e, UpdateError) else "The new version could not be fetched."
            self.when = ""
            self._keep()

    def _trusted(self, url: str) -> bool:
        """GitHub hands its files out from addresses of its own. Nothing else is followed."""
        to = urlsplit(url)
        if f"{to.scheme}://{to.netloc}" == self._home:
            return True
        host = to.hostname or ""
        return to.scheme == "https" and (host == "github.com" or host.endswith(".githubusercontent.com"))

    @contextlib.asynccontextmanager
    async def _open(self, client: httpx.AsyncClient, url: str) -> AsyncIterator[httpx.Response]:
        for _ in range(5):
            if not self._trusted(url):
                raise UpdateError("The download led away from GitHub, so it was stopped.")
            async with client.stream("GET", url) as answer:
                if answer.is_redirect:
                    url = urljoin(url, answer.headers["location"])
                    continue
                answer.raise_for_status()
                yield answer
                return
        raise UpdateError("The download led in circles.")

    async def _download(self, release: Release) -> None:
        target = self._setup(release)
        part = target.with_suffix(".part")
        self.folder.mkdir(parents=True, exist_ok=True)
        check = hashlib.sha256()
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, read=60.0), headers={"User-Agent": "VOID"}
        ) as client:
            async with self._open(client, release.file) as answer:
                with part.open("wb") as out:
                    async for piece in answer.aiter_bytes(1 << 18):
                        self.done += len(piece)
                        if self.done > release.size:
                            raise UpdateError("The file is not the one that was announced.")
                        check.update(piece)
                        out.write(piece)
        if self.done != release.size or check.hexdigest() != release.sha256:
            part.unlink(missing_ok=True)
            raise UpdateError("The file did not arrive intact. Try it again.")
        os.replace(part, target)

    async def cancel(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    def set_daily(self, on: bool) -> None:
        self.look_daily = on
        self._keep()

    def seen(self) -> None:
        """The owner has read how the last update went."""
        (self.folder / "result.json").unlink(missing_ok=True)

    async def watch(self) -> None:
        """Once a day, quietly. Goes on with what was chosen before, when V.O.I.D. was closed too early for it."""
        await asyncio.sleep(FIRST_LOOK_S)
        while True:
            if self.look_daily and self._now() - self.looked_at >= EVERY_S:
                with contextlib.suppress(UpdateError):
                    await self.look()
            if self.when == "close" and not self.ready and not self.fetching:
                with contextlib.suppress(UpdateError):
                    await self.choose("close")
            await asyncio.sleep(3600)
