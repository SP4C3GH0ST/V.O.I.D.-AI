"""VOID's general hands: its own code, shell commands, and looking at images."""

from pathlib import Path

import pytest

from void.agents.factory import KNOWN_TOOLS
from void.control import workbench
from void.runtime.toolbox import Toolbox


def test_run_python_runs_code_void_wrote(tmp_path: Path) -> None:
    done = workbench.run_python(tmp_path, "from PIL import Image\nprint(Image.new('RGB', (3, 2)).size)")
    assert done["ok"] and "(3, 2)" in str(done["stdout"])
    assert not list((tmp_path / "work").glob("step_*.py"))


def test_run_shell_returns_output(tmp_path: Path) -> None:
    done = workbench.run_shell(tmp_path, "Write-Output 'hello void'")
    assert done["ok"] and "hello void" in str(done["stdout"])


def test_view_image_returns_a_picture(tmp_path: Path) -> None:
    from PIL import Image

    path = workbench.work_dir(tmp_path) / "art.png"
    Image.new("RGBA", (64, 64), (255, 255, 255, 0)).save(path)
    image, info = workbench.look_at_image(workbench.resolve_image(tmp_path, "art.png"))
    assert image and "64x64" in info


def test_general_tools_are_offered_for_an_app_task(tmp_path: Path) -> None:
    box = Toolbox(tmp_path, "edit the current ChatGPT tile on tile board and give it a premium white logo")
    names = {s["function"]["name"] for s in box.specs()}
    assert {"run_python", "run_shell", "download_file", "view_image", "screen_see", "web_search"} <= names
    assert not any(n.startswith("tileboard") for n in names)
    result = box.run("view_image", {"path": "missing.png"})
    assert not result.verified


def test_specialists_never_get_shell_or_screen_hands() -> None:
    blocked = {
        "run_python",
        "run_shell",
        "download_file",
        "view_image",
        "run_script",
        "screen_see",
        "set_lighting",
        "close_app",
    }
    assert not blocked & KNOWN_TOOLS


def test_view_image_refuses_a_path_outside_the_workspace(tmp_path: Path) -> None:
    outside = tmp_path.parent / "secret.png"
    outside.write_bytes(b"not-an-image")
    with pytest.raises(workbench.WorkbenchError):
        workbench.resolve_image(tmp_path, str(outside))
    shots = tmp_path / "screenshots"
    shots.mkdir()
    (shots / "shot.png").write_bytes(b"x")
    with pytest.raises(workbench.WorkbenchError):
        workbench.resolve_image(tmp_path, "../screenshots/shot.png")


def test_download_refuses_loopback_and_plain_http(tmp_path: Path) -> None:
    for url in ("http://example.com/logo.png", "https://127.0.0.1/logo.png", "https://localhost/logo.png"):
        with pytest.raises(workbench.WorkbenchError):
            workbench.download(tmp_path, url)


def test_child_process_does_not_see_void_secrets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VOID_API_TOKEN", "should-not-leak")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "should-not-leak")
    done = workbench.run_python(
        tmp_path, "import os\nprint('VOID_API_TOKEN' in os.environ, 'AWS_ACCESS_KEY_ID' in os.environ)"
    )
    assert done["ok"] and "False False" in str(done["stdout"])


def test_shell_and_downloads_stay_off_ordinary_chat_and_private_turns(tmp_path: Path) -> None:
    chat = Toolbox(tmp_path, "what is the weather tomorrow")
    assert "run_shell" not in {s["function"]["name"] for s in chat.specs()}
    assert not chat.run("run_shell", {"command": "Write-Output hi"}).verified
    task = Toolbox(tmp_path, "edit the ChatGPT tile on tile board")
    task._private = True
    assert not task.run("run_python", {"code": "print(1)"}).verified
    assert not task.run("download_file", {"url": "https://example.com/logo.png"}).verified
