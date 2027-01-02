"""Looking for, checking and fetching a new version. GitHub is a small server on this PC."""

from __future__ import annotations

import asyncio
import hashlib
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from void import updates
from void.control.guard import refuse_if_unsafe
from void.settings import Settings
from void.signing import public_key, sign, statement
from void.updates import PAGE, REPO, UpdateError, Updates, newer, read_release
from void.version import VERSION

ROOT = Path(__file__).resolve().parent.parent
PROGRAM = b"a setup program " * 5_000
SHA256 = hashlib.sha256(PROGRAM).hexdigest()
SECRET, COMMIT = bytes(range(32)), "c0" * 20


def seal(version: str, secret: bytes = SECRET, sha256: str = SHA256) -> bytes:
    signature = sign(secret, statement(version, sha256, COMMIT)).hex()
    return json.dumps({"commit": COMMIT, "signature": signature}).encode()


class Page:
    """What GitHub would say, and the file it would hand out."""

    def __init__(self) -> None:
        self.release: dict[str, Any] | None = None
        self.file = PROGRAM
        self.seal = b""
        self.to = ""
        self.asked: list[dict[str, str]] = []
        page = self

        class Answer(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                page.asked.append(dict(self.headers))
                if self.path == "/latest":
                    body = json.dumps(page.release).encode()
                    self.send_response(200 if page.release else 404)
                elif self.path.endswith(".sig"):
                    body = page.seal
                    self.send_response(200)
                elif page.to and self.path != "/second":
                    body = b""
                    self.send_response(302)
                    self.send_header("Location", page.to)
                else:
                    body = page.file
                    self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Answer)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def offer(self, version: str, **more: object) -> None:
        name = f"VOID-Setup-{version}.exe"
        asset = {
            "name": name,
            "size": len(PROGRAM),
            "digest": f"sha256:{SHA256}",
            "browser_download_url": f"{self.url}/{name}",
        }
        self.seal = seal(version)
        sealed = {"name": f"{name}.sig", "size": 300, "browser_download_url": f"{self.url}/{name}.sig"}
        self.release = {
            "tag_name": f"v{version}",
            "name": f"V.O.I.D. {version}",
            "body": "- New: one thing",
            "html_url": f"https://github.com/{REPO}/releases/tag/v{version}",
            "assets": [{**asset, **more}, sealed],
        }


@pytest.fixture
def page() -> Iterator[Page]:
    made = Page()
    yield made
    made.server.shutdown()


@pytest.fixture
def void(tmp_path: Path, page: Page) -> Updates:
    (tmp_path / "program").mkdir()
    return at(tmp_path, page)


def at(tmp_path: Path, page: Page, now: float = 1_000_000.0, version: str = "0.8.34") -> Updates:
    return Updates(
        tmp_path / "update",
        root=tmp_path / "program",
        version=version,
        page=f"{page.url}/latest",
        key=public_key(SECRET),
        now=lambda: now,
    )


async def _settled(void: Updates) -> None:
    for _ in range(500):
        if not void.fetching:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the download does not end")


def _plan(void: Updates) -> dict[str, Any]:
    found: dict[str, Any] = json.loads((void.folder / "plan.json").read_text("utf-8"))
    return found


def test_every_place_names_the_same_version() -> None:
    def json_at(path: str) -> dict[str, Any]:
        found: dict[str, Any] = json.loads((ROOT / path).read_text("utf-8"))
        return found

    assert f'\nversion = "{VERSION}"\n' in (ROOT / "pyproject.toml").read_text("utf-8")
    for package in ("apps/desktop/package.json", "packages/contracts/package.json"):
        assert json_at(package)["version"] == VERSION
    assert json_at("apps/desktop/package.json")["devDependencies"]["@void/contracts"] == VERSION
    assert json_at("packages/contracts/openapi.json")["info"]["version"] == VERSION
    locked = json_at("package-lock.json")["packages"]
    assert locked["apps/desktop"]["version"] == locked["packages/contracts"]["version"] == VERSION
    assert f"VOID-Setup-{VERSION}.exe" in (ROOT / "README.md").read_text("utf-8")


def test_versions_are_compared_by_their_numbers() -> None:
    assert newer("0.8.100", "0.8.34") and newer("v1.0.0", "0.9.999") and newer("0.9.0", "0.8.34")
    assert not newer("0.8.34", "0.8.34") and not newer("0.8.9", "0.8.34")
    assert not newer("1.0", "0.8.34") and not newer("2.0.0-beta", "0.8.34") and not newer("", "0.8.34")


async def test_a_new_version_is_found_and_nothing_personal_is_sent(void: Updates, page: Page) -> None:
    await void.look()
    assert void.status()["state"] == "current" and not void.status()["asks"]
    page.offer("0.8.35")
    await void.look()
    told = void.status()
    assert (told["state"], told["asks"], told["new_version"]) == ("available", True, "0.8.35")
    assert told["notes"] == "- New: one thing" and told["size"] == len(PROGRAM)
    assert page.asked[-1]["User-Agent"] == "VOID" and "Cookie" not in page.asked[-1]


@pytest.mark.parametrize("version", ["0.8.34", "0.8.9", "0.1.0"])
async def test_the_same_or_an_older_one_is_not_offered(void: Updates, page: Page, version: str) -> None:
    page.offer(version)
    await void.look()
    assert void.status()["state"] == "current"


def test_only_a_finished_release_with_a_sound_setup_program_counts(page: Page) -> None:
    page.offer("0.8.35")
    release = page.release
    assert release is not None
    good = read_release(release, page.url)
    assert good is not None and good.file
    assert read_release({**release, "draft": True}, page.url) is None
    assert read_release({**release, "prerelease": True}, page.url) is None
    assert read_release({**release, "tag_name": "nightly"}, page.url) is None
    assert read_release(["not", "one"], page.url) is None
    for wrong in (
        {"browser_download_url": "https://example.org/VOID-Setup-0.8.35.exe"},
        {"digest": None},
        {"digest": "sha256:12"},
        {"size": 0},
        {"size": 10**12},
        {"name": "other.exe"},
    ):
        page.offer("0.8.35", **wrong)
        bad = read_release(page.release, page.url)
        assert bad is not None and not bad.file, wrong


@pytest.mark.parametrize("fault", ["another key", "another file", "another version", "nothing", "no text"])
async def test_only_what_is_signed_with_the_key_is_offered(void: Updates, page: Page, fault: str) -> None:
    page.offer("0.8.36")
    page.seal = {
        "another key": seal("0.8.36", secret=bytes(32)),
        "another file": seal("0.8.36", sha256="ab" * 32),
        "another version": seal("0.8.35"),
        "nothing": b"",
        "no text": bytes(range(256)) * 40,
    }[fault]
    await void.look()
    assert void.found is None and "not signed" in void.status()["problem"]
    with pytest.raises(UpdateError, match="no newer version"):
        await void.choose("now")
    page.offer("0.8.36")
    await void.look()
    assert void.found is not None and void.found.commit == COMMIT and not void.status()["problem"]


async def test_update_now_fetches_checks_and_plans(void: Updates, page: Page) -> None:
    page.offer("0.8.35")
    await void.look()
    await void.choose("now")
    await _settled(void)
    assert void.status()["state"] == "ready" and not void.status()["asks"]
    plan = _plan(void)
    assert plan["reopen"] is True and plan["version"] == "0.8.35" and plan["git"] is False
    assert (void.folder / plan["file"]).read_bytes() == PROGRAM
    assert plan["sha256"] == hashlib.sha256(PROGRAM).hexdigest()


async def test_when_i_close_it_is_remembered_and_does_not_open_again(
    void: Updates, page: Page, tmp_path: Path
) -> None:
    page.offer("0.8.35")
    await void.look()
    await void.choose("close")
    await _settled(void)
    assert _plan(void)["reopen"] is False
    # After a restart without the update, because the PC was switched off.
    again = at(tmp_path, page)
    assert again.status()["state"] == "ready" and again.status()["when"] == "close"
    # After the update nothing is left of it.
    done = at(tmp_path, page, version="0.8.35")
    assert done.status()["state"] == "current" and not list(done.folder.glob("VOID-Setup-*"))
    assert not (done.folder / "plan.json").exists()


async def test_later_asks_again_the_next_day(void: Updates, page: Page, tmp_path: Path) -> None:
    page.offer("0.8.35")
    await void.look()
    await void.choose("close")
    await _settled(void)
    await void.choose("later")
    assert not void.status()["asks"] and not (void.folder / "plan.json").exists()
    assert not at(tmp_path, page, now=1_000_000.0 + 3600).status()["asks"]
    assert at(tmp_path, page, now=1_000_000.0 + 25 * 3600).status()["asks"]
    # A newer one is worth asking for at once.
    page.offer("0.8.36")
    await void.look()
    assert void.status()["asks"]


async def test_a_file_that_is_not_the_announced_one_is_thrown_away(void: Updates, page: Page) -> None:
    page.offer("0.8.35")
    await void.look()
    for wrong in (PROGRAM[:-1] + b"!", PROGRAM[:-9], PROGRAM + b"more"):
        page.file = wrong
        await void.choose("now")
        await _settled(void)
        told = void.status()
        assert told["state"] == "available" and told["problem"] and told["when"] == ""
        assert not (void.folder / "plan.json").exists() and not list(void.folder.glob("*.exe"))


async def test_the_download_does_not_leave_github(void: Updates, page: Page) -> None:
    page.offer("0.8.35")
    await void.look()
    page.to = "https://example.org/VOID-Setup-0.8.35.exe"
    await void.choose("now")
    await _settled(void)
    assert "away from GitHub" in void.status()["problem"]
    page.to = "/second"
    await void.choose("now")
    await _settled(void)
    assert void.status()["state"] == "ready"


def test_where_files_may_come_from() -> None:
    real = Updates(Path("nowhere"), page=PAGE)
    assert real._trusted("https://github.com/x") and real._trusted("https://objects.githubusercontent.com/x")
    for bad in (
        "http://github.com/x",
        "https://github.com.example.org/x",
        "https://githubusercontent.com.example.org/x",
        "https://evilgithubusercontent.com/x",
        "file:///c:/x",
    ):
        assert not real._trusted(bad), bad


async def test_a_full_drive_is_said_before_anything_is_fetched(
    void: Updates, page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    page.offer("0.8.35")
    await void.look()
    monkeypatch.setattr(updates, "ROOM", 1 << 60)
    with pytest.raises(UpdateError, match="4 GB free"):
        await void.choose("now")
    assert void.status()["state"] == "available"


async def test_a_copy_from_git_is_updated_with_git(
    void: Updates, page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    (void.root / ".git").mkdir()
    page.offer("0.8.35")
    await void.look()
    assert void.status()["state"] == "available" and void.status()["size"] == 0
    monkeypatch.setattr(updates, "_changed_files", lambda _root: True)
    with pytest.raises(UpdateError, match="not committed"):
        await void.choose("close")
    monkeypatch.setattr(updates, "_changed_files", lambda _root: False)
    await void.choose("close")
    await _settled(void)
    plan = _plan(void)
    assert plan["git"] and plan["version"] == "0.8.35" and not plan["file"] and not plan["reopen"]
    assert plan["commit"] == COMMIT


async def test_after_a_fault_the_owner_decides_again(void: Updates, page: Page, tmp_path: Path) -> None:
    page.offer("0.8.35")
    await void.look()
    await void.choose("close")
    await _settled(void)
    (void.folder / "result.json").write_text(
        '\ufeff{"version": "0.8.35", "ok": false, "message": "npm ci failed"}', encoding="utf-8"
    )
    again = at(tmp_path, page)
    told = again.status()
    assert told["asks"] and told["when"] == "" and told["last"] == {
        "version": "0.8.35", "ok": False, "message": "npm ci failed",
    }  # fmt: skip
    again.seen()
    assert again.status()["last"] is None


async def test_looking_can_be_switched_off_and_offline_is_said(
    void: Updates, page: Page, tmp_path: Path
) -> None:
    void.set_daily(False)
    assert at(tmp_path, page).look_daily is False
    void.page = "http://127.0.0.1:9/latest"
    with pytest.raises(UpdateError, match="online"):
        await void.look()
    assert not void.looking


def test_no_tool_reaches_the_updates() -> None:
    users = {
        path.relative_to(ROOT).as_posix()
        for folder in ("void", "services")
        for path in (ROOT / folder).rglob("*.py")
        if "void.updates" in path.read_text(encoding="utf-8") and path.name != "updates.py"
    }
    assert users == {"void/settings.py", "services/api/app.py"}
    for command in (
        rf"powershell -File '{ROOT}\scripts\update.ps1'",
        r"cat $env:LOCALAPPDATA\VOID\update\plan.json",
        "start C:/Users/x/AppData/Local/VOID/update/x.exe",
        r".\VOID-Setup-1.2.3.exe /VERYSILENT",
    ):
        with pytest.raises(ValueError, match="buttons in its window"):
            refuse_if_unsafe(command)
    for harmless in ("winget upgrade --all", r"powershell -File C:\mine\update.ps1", "git pull"):
        refuse_if_unsafe(harmless)


def test_new_versions_come_from_one_page_only() -> None:
    assert Settings().update_page == PAGE
    assert Settings(update_page="http://127.0.0.1:5/latest").update_page.endswith("/latest")
    with pytest.raises(ValueError, match="own page on GitHub"):
        Settings(update_page="https://example.org/latest")
