"""Do-not-open / in-chat-only must not launch apps."""

from pathlib import Path

from void.runtime.intent import forbids_opening
from void.runtime.toolbox import Toolbox


def test_do_not_open_is_detected() -> None:
    assert forbids_opening("Do not open any app")
    assert forbids_opening("Don't open anything")
    assert forbids_opening("entire code right here in the chat")
    assert not forbids_opening("Open Spotify please")


def test_toolbox_refuses_open_app_when_forbidden(tmp_path: Path) -> None:
    box = Toolbox(tmp_path, "Create basic code in the chat. Do not open any app.")
    assert box._forbid_open
    assert not box._open_asked
    result = box.run("open_app", {"name": "Notepad"})
    assert not result.verified
    assert "chat" in result.summary.casefold() or "chat" in result.for_model.casefold()


def test_create_note_does_not_need_open(tmp_path: Path) -> None:
    box = Toolbox(tmp_path, "create a python script in the chat. do not open any app")
    result = box.run(
        "create_note",
        {"filename": "hello.py", "text": 'print("hi")\n'},
    )
    assert result.verified
    assert result.detail and result.detail.get("opened") is False
    assert str(result.detail.get("file", {}).get("name", "")).endswith(".py")
