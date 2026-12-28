"""Workspace files can be previewed and revealed without leaving the PC."""

from pathlib import Path

import pytest

from void.control import documents


def test_text_preview_and_openable_markdown(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    path = workspace / "projects" / "note.md"
    path.parent.mkdir()
    path.write_text("# Hello\n\nBody", encoding="utf-8")
    kind, text = documents.read_preview(path)
    assert kind == "text" and text is not None and "Hello" in text
    assert ".md" in documents.OPENABLE


def test_import_keeps_any_file_and_reads_text(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    path = documents.import_owner_file(workspace, "notes.cfg", b"alpha=1\n")
    assert path.parent.name == "inbox"
    assert path.read_bytes() == b"alpha=1\n"
    kind, text = documents.read_preview(path)
    assert kind == "text" and text is not None and "alpha=1" in text
    binary = documents.import_owner_file(workspace, "blob.dat", b"\x00\x01\x02")
    kind, text = documents.read_preview(binary)
    assert kind == "file" and text is None


def test_reveal_rejects_files_outside_the_workspace(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("no", encoding="utf-8")
    with pytest.raises(ValueError, match="workspace"):
        documents.reveal_file(workspace, outside)
