"""What is learned from use stays small, local, and only counts what really repeats."""

from __future__ import annotations

from pathlib import Path

import pytest

from void.personal import habits


@pytest.fixture(autouse=True)
def _own_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VOID_PERSONAL_DIR", str(tmp_path))


def test_a_window_choice_is_remembered_after_three_equal_answers() -> None:
    for _ in range(2):
        habits.note_window("Microsoft Store", "here")
    assert habits.preferred_window("microsoft store") is None
    habits.note_window("Microsoft Store", "new")
    habits.note_window("Microsoft Store", "here")
    assert habits.preferred_window("Microsoft Store") is None, "a different answer starts the count again"
    for _ in range(2):
        habits.note_window("Microsoft Store", "here")
    assert habits.preferred_window("Microsoft Store") == "here"


def test_always_counts_at_once_and_can_be_taken_back() -> None:
    habits.note_window("Spotify", "new", always=True)
    assert habits.preferred_window("spotify") == "new"
    habits.forget_window("Spotify")
    assert habits.preferred_window("spotify") is None


def test_a_task_is_repeated_only_after_it_came_back() -> None:
    said = ("tidy my desktop icons", "Please tidy the desktop icons", "tidy desktop icons, sir")
    assert not habits.is_repeated(said[0])
    assert [habits.note_task(s) for s in said] == [1, 2, 3]
    assert habits.is_repeated("tidy my desktop icons")
    assert not habits.is_repeated("tidy my downloads folder")


def test_nothing_secret_is_kept(tmp_path: Path) -> None:
    assert habits.note_task("log in with password = hunter2secret") == 0
    assert not (tmp_path / "habits.json").exists()


def test_a_broken_file_does_not_stop_anything(tmp_path: Path) -> None:
    (tmp_path / "habits.json").write_text("[not json", encoding="utf-8")
    assert habits.route_for("Spotify") is None
    habits.note_route("Spotify", "field")
    assert habits.route_for("spotify") == "field"
