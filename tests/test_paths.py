"""T05 (basic): writes inside the approved root resolve; escapes are denied."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from void.security.paths import PathPolicyError, resolve_in_workspace


@pytest.fixture
def root(tmp_path: Path) -> Path:
    ws = tmp_path / "workspace"
    (ws / "project").mkdir(parents=True)
    (tmp_path / "outside").mkdir()
    return ws


def make_junction(link: Path, target: Path) -> None:
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)


@pytest.mark.parametrize("rel", ["notes.md", "project/report.md", "project\\sub\\new.txt", "a b/c.d.txt"])
def test_allows_paths_inside_root(root: Path, rel: str) -> None:
    out = resolve_in_workspace(root, rel)
    assert out.is_relative_to(Path(os.path.realpath(root)))


@pytest.mark.parametrize(
    "rel",
    [
        "../outside/x.txt",
        "project/../../outside/x.txt",
        "project/./x.txt",
        "C:\\Windows\\win.ini",
        "C:relative.txt",
        "/etc/passwd",
        "\\rooted.txt",
        "\\\\server\\share\\x.txt",
        "//server/share/x.txt",
        "\\\\?\\C:\\Windows\\win.ini",
        "\\\\.\\pipe\\x",
        "notes.md:hidden",
        "notes.md::$DATA",
        "CON",
        "project/nul.txt",
        "COM1.log",
        "trailing.",
        "trailing ",
        "project//x.txt",
        "",
        "a" * 401,
        "bad\x00name",
        "what?.txt",
    ],
)
def test_rejects_forbidden_forms(root: Path, rel: str) -> None:
    with pytest.raises(PathPolicyError):
        resolve_in_workspace(root, rel)


@pytest.mark.skipif(sys.platform != "win32", reason="NTFS junctions are Windows-only")
def test_rejects_junction_escape(root: Path, tmp_path: Path) -> None:
    make_junction(root / "escape", tmp_path / "outside")
    with pytest.raises(PathPolicyError, match="link or junction"):
        resolve_in_workspace(root, "escape/secret.txt")


@pytest.mark.skipif(sys.platform != "win32", reason="NTFS junctions are Windows-only")
def test_rejects_junction_even_when_target_is_inside_root(root: Path) -> None:
    make_junction(root / "alias", root / "project")
    with pytest.raises(PathPolicyError):
        resolve_in_workspace(root, "alias/report.md")


def test_rejects_symlink_escape(root: Path, tmp_path: Path) -> None:
    try:
        os.symlink(tmp_path / "outside", root / "sym", target_is_directory=True)
    except OSError:
        pytest.skip("Creating symlinks needs Developer Mode or admin on Windows")
    with pytest.raises(PathPolicyError):
        resolve_in_workspace(root, "sym/x.txt")


@pytest.mark.skipif(sys.platform != "win32", reason="NTFS junctions are Windows-only")
def test_rejects_root_that_is_a_junction(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    make_junction(tmp_path / "linked-root", real)
    with pytest.raises(PathPolicyError, match="root"):
        resolve_in_workspace(tmp_path / "linked-root", "x.txt")


def test_rejects_relative_root(tmp_path: Path) -> None:
    with pytest.raises(PathPolicyError):
        resolve_in_workspace(Path("relative-root"), "x.txt")
