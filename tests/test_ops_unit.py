"""Chat ops helpers that do not need a live database."""

from pathlib import Path

from void.runtime.file_intent import correct_asr, requested_file_tool
from void.runtime.toolbox import Toolbox


def test_ops_tools_hidden_without_ops(tmp_path: Path) -> None:
    box = Toolbox(tmp_path, "remember that I like tea")
    names = {s["function"]["name"] for s in box.specs()}
    assert "remember" not in names
    assert "create_spreadsheet" in names


def test_ops_tools_offered_with_ops(tmp_path: Path) -> None:
    class FakeOps:
        pass

    box = Toolbox(tmp_path, "hello", ops=FakeOps())
    names = {s["function"]["name"] for s in box.specs()}
    assert {"remember", "create_project", "propose_agents", "list_workflows"} <= names


def test_correct_speech_refuses_a_window_correction(tmp_path: Path) -> None:
    class FakeOps:
        def correct_speech(self, heard: str, meant: str) -> str:
            raise AssertionError("speech map must not store a window correction")

    box = Toolbox(
        tmp_path,
        "The window on my right screen is not file explorer. It is YouTube music.",
        ops=FakeOps(),
    )
    result = box.run("correct_speech", {"heard": "file explorer", "meant": "YouTube Music"})
    assert result.verified is False
    assert "speech correction" in result.for_model.casefold()


def test_remember_and_project_words_detected() -> None:
    assert requested_file_tool("create a spreadsheet please") == "create_spreadsheet"
    assert "chat" in correct_asr("show it in the channel").casefold()
