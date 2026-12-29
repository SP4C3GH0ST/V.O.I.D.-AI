"""Create + run scripts in chat without Notepad."""

from pathlib import Path

from void.control.scripts import run_file
from void.runtime.file_intent import wants_run
from void.runtime.toolbox import Toolbox


def test_wants_run_create_and_execute() -> None:
    assert wants_run("create a python script and run it")
    assert wants_run("write some code and execute it")
    assert not wants_run("create a note about running shoes")
    assert not wants_run(
        "create a Python code and run it right here on chat. create a small website, a webpage"
    )


def test_run_file_prints_output(tmp_path: Path) -> None:
    script = tmp_path / "hello.py"
    script.write_text('print("Hello from VOID")\n', encoding="utf-8")
    done = run_file(tmp_path, script)
    assert done["ok"] is True
    assert "Hello from VOID" in str(done["stdout"])


def test_toolbox_create_then_run_deletes_scratch(tmp_path: Path) -> None:
    box = Toolbox(tmp_path, "create a basic python script and run it. do not open any app")
    created = box.run(
        "create_note",
        {"filename": "hello.py", "text": 'print("ok")\n'},
    )
    assert created.verified
    assert created.detail and created.detail.get("opened") is False
    path = box._last_file
    assert path is not None and path.is_file()
    ran = box.run("run_script", {"path": "hello.py"})
    assert ran.verified
    assert "ok" in ran.for_model
    assert "deleted" in ran.summary.casefold()
    assert path is None or not path.is_file()


def test_saved_script_stays_when_asked_to_keep(tmp_path: Path) -> None:
    box = Toolbox(tmp_path, "create a python script in the chat as an artifact and save it")
    created = box.run("create_note", {"filename": "keep.py", "text": 'print("keep")\n'})
    assert created.verified
    path = box._last_file
    assert path is not None and path.is_file()
    ran = box.run("run_script", {"path": "keep.py"})
    assert ran.verified
    assert path.is_file()
