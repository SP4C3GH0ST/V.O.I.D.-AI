"""Models that came out after the ones V.O.I.D. was tried with: which are shown, and that nothing else is."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

from tests.model_library import write
from void.models import facts, newest, pc, tune
from void.models.newest import New, Newest
from void.models.pc import Pc

windows = pytest.mark.skipif(sys.platform != "win32", reason="a Windows script")
HOME = Pc("a card", 16.0, 32.0, 8)
ONE = New(
    "aurora-3:9b",
    "Aurora 3 9B",
    6.1,
    "talking",
    "Apache 2.0",
    "About it.",
    "https://ollama.com/library/aurora-3",
)


@pytest.fixture
def library(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = write(tmp_path / "library")
    monkeypatch.setenv("VOID_MODEL_LIBRARY", str(folder))
    return folder


@windows
@pytest.mark.parametrize(
    ("card", "memory", "expected"),
    [
        (16, 32, ["aurora-3:9b", "codesmith:12b"]),
        (24, 64, ["aurora-3:27b", "codesmith:12b"]),
        (8, 16, []),
        (0, 16, []),
    ],
)
def test_only_what_is_newer_fits_and_is_used_by_many_is_shown(
    library: Path, tmp_path: Path, card: int, memory: int, expected: list[str]
) -> None:
    found = newest.newest(tmp_path / "kept.json", Pc("a card" if card else "", card, memory, 8))
    assert not found.error and [m.id for m in found.models] == expected
    for m in found.models:
        # The file for guessing ahead is not counted, and the model fits beside Windows and a conversation.
        assert 0 < m.gb < card - 2, m
        assert m.about.isascii() and "&" not in m.about.replace("coding & agents", ""), m.about
    if card == 16:
        aurora, smith = found.models
        assert aurora.name == "Aurora 3 9B" and aurora.licence == "Apache 2.0" and smith.licence == "its own"
        assert "looking at the screen" in aurora.why and smith.why == "pages and code"
        assert "900 thousand times" in aurora.about or "901 thousand times" in aurora.about


@windows
def test_a_library_that_looks_different_is_told_and_the_last_list_stays(
    library: Path, tmp_path: Path
) -> None:
    kept = tmp_path / "kept.json"
    first = newest.newest(kept, HOME, now=lambda: 1e6)
    assert len(first.models) == 2
    (library / "library.html").write_text("<html>We have moved.</html>", encoding="utf-8")
    assert newest.newest(kept, HOME, now=lambda: 1e6 + 3600) == first, "it is asked once a day"
    later = newest.newest(kept, HOME, now=lambda: 1e6 + 90_000)
    assert later.models == first.models and later.error == newest.UNREACHABLE


@pytest.mark.skipif(sys.platform != "win32", reason="nothing is looked up elsewhere")
def test_another_pc_or_a_broken_file_is_looked_up_anew(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("VOID_MODEL_LIBRARY", raising=False)
    kept, asked = tmp_path / "a" / "kept.json", []

    def ask(where: Pc) -> tuple[New, ...]:
        asked.append(where.card_gb)
        return (ONE,)

    assert newest.newest(kept, HOME, lambda: 1e6, ask) == Newest(1e6, (ONE,))
    newest.newest(kept, HOME, lambda: 1e6 + 5, ask)
    newest.newest(kept, Pc("a card", 24.0, 32.0, 8), lambda: 1e6 + 5, ask)
    kept.write_text("{broken", encoding="utf-8")
    newest.newest(kept, HOME, lambda: 1e6 + 5, ask)
    assert asked == [16.0, 24.0, 16.0]
    monkeypatch.setenv("VOID_MODEL_LIBRARY", "off")
    assert newest.newest(kept, HOME, lambda: 9e9, ask) == Newest()


def test_the_script_counts_the_room_as_the_program_does() -> None:
    script = newest.SCRIPT.read_text(encoding="utf-8")
    told = {k: float(v) for k, v in re.findall(r"\$(desktop|scratch|window|perToken) = ([\d.]+)", script)}
    assert told == {
        "desktop": pc.DESKTOP_GB,
        "scratch": facts.SCRATCH_GB,
        "window": tune.WINDOW,
        "perToken": 60_000,
    }


def test_nothing_about_the_pc_is_in_the_question() -> None:
    script = newest.SCRIPT.read_text(encoding="utf-8")
    addresses = set(re.findall(r"https://[^'\"$ )]+", script))
    assert {a.split("/")[2] for a in addresses} == {"ollama.com", "registry.ollama.ai"}
    asks = [line for line in script.splitlines() if "Invoke-WebRequest" in line]
    assert len(asks) == 1 and "-Body" not in asks[0] and "-Headers" not in asks[0]
    assert json.dumps(script).isascii(), "Windows PowerShell reads other letters wrongly"
