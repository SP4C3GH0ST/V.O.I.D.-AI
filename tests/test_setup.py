"""What the Windows setup program relies on: its table of models, the chosen folders, and the check of the PC."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import pytest

from void.models import table
from void.models.pc import Pc
from void.models.shelf import advice
from void.personal import models
from void.pictures import __main__ as pictures
from void.pictures.catalog import OFFERED
from void.pictures.studio import Studio
from void.settings import Settings

ROOT = Path(__file__).resolve().parent.parent


def test_every_pc_in_the_table_gets_a_model_to_talk_with() -> None:
    pcs: dict[tuple[str, str], list[tuple[str, ...]]] = defaultdict(list)
    for row in table.rows():
        assert len(row) == len(table.COLUMNS) and re.fullmatch(r"\d+\.\d", row[5]), row
        assert "\t" not in "".join(row) and "".join(row).isascii(), row
        pcs[row[0], row[1]].append(row)
    assert set(pcs) == {(str(c), str(m)) for c in table.CARDS for m in table.MEMORY}
    for (card, memory), rows in pcs.items():
        needed = [r[3] for r in rows if r[6] == "1"]
        assert rows[0][6] == "1" and [r[6] for r in rows] == sorted(r[6] for r in rows), "most useful first"
        assert advice(Pc("a card", float(card), float(memory), 8))["chat"] in needed
        assert len({r[3] for r in rows}) == len(rows), "one model is offered twice"


def test_the_setup_program_reads_the_columns_the_table_has() -> None:
    script = (ROOT / "installer" / "void.iss").read_text(encoding="utf-8")
    assert f"Cell.Count < {len(table.COLUMNS)}" in script
    read = {int(n) for n in re.findall(r"Cell\[(\d+)\]", script)}
    assert read == set(range(len(table.COLUMNS)))
    # What it hands over is what install.ps1 asks for.
    asked = set(
        re.findall(r"\$chosen\.(\w+)", (ROOT / "scripts" / "install.ps1").read_text(encoding="utf-8"))
    )
    assert set(re.findall(r'"(\w+)": ', script)) == asked | {"pictures", "voice"}


def test_folders_from_the_setup_are_used_and_what_is_here_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VOID_PERSONAL_DIR", str(tmp_path / "personal"))
    monkeypatch.setattr(models, "discover", lambda: {})
    here = tmp_path / "already" / "whisper"
    here.mkdir(parents=True)
    models.save_models({"whisper": str(here)})
    found = models.settle_in(voice=tmp_path / "v", pictures=tmp_path / "p")
    assert found["whisper"] == str(here) and not (tmp_path / "v" / "whisper").exists()
    assert models.folder_for("kokoro") == tmp_path / "v" / "kokoro" and (tmp_path / "v" / "speaker").is_dir()
    assert models.folder_for("image") == tmp_path / "p" / "image" and (tmp_path / "p" / "video").is_dir()
    assert models.settle_in(voice=tmp_path / "other") == found, "a second run moves nothing"


def test_made_files_go_to_the_chosen_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("VOID_WORKSPACE_ROOT", raising=False)
    usual = Path.home() / "Downloads" / "VOID"
    told = tmp_path / "VOID" / "personal" / "files.json"
    told.parent.mkdir(parents=True)
    for text, folder in (
        (None, usual),
        (json.dumps({"folder": str(tmp_path / "made")}), tmp_path / "made"),
        ("{broken", usual),
        ("[]", usual),
        (json.dumps({"folder": "not/whole"}), usual),
    ):
        if text is not None:
            told.write_text(text, encoding="utf-8")
        assert Settings().workspace_dir == folder


def test_a_folder_on_a_drive_that_is_gone_does_not_stop_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gone = next((f"{d}:\\VOID" for d in "QRSTUVWXYZ" if not Path(f"{d}:\\").exists()), None)
    if gone is None or sys.platform != "win32":
        pytest.skip("every letter is a drive here")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("VOID_WORKSPACE_ROOT", raising=False)
    told = tmp_path / "VOID" / "personal" / "files.json"
    told.parent.mkdir(parents=True)
    told.write_text(json.dumps({"folder": gone}), encoding="utf-8")
    assert Settings().workspace_dir == Path.home() / "Downloads" / "VOID"


async def test_a_picture_model_is_fetched_only_when_it_may_be(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fetched: list[str] = []

    class Work:
        finished, total, done, error = True, 0, 0, ""

    def set_up(_self: Studio, model: object) -> Work:
        fetched.append(getattr(model, "id", ""))
        return Work()

    monkeypatch.setattr(Studio, "set_up", set_up)
    monkeypatch.setattr(Studio, "missing", lambda _s, _m: ["a file"])
    barred = next(m for m in OFFERED if m.barred)
    free = next(m for m in OFFERED if not m.barred)
    monkeypatch.setattr("void.models.pc.country", lambda: sorted(barred.barred)[0])
    assert await pictures.get("no-such-model") == 2
    assert await pictures.get(barred.id) == 0 and fetched == []
    assert "leaves out the country" in capsys.readouterr().out
    assert await pictures.get(free.id) == 0 and fetched == [free.id]
    Work.error = "the drive is full"
    assert await pictures.get(free.id) == 1
    monkeypatch.setattr(Studio, "missing", lambda _s, _m: [])
    assert await pictures.get(free.id) == 0 and len(fetched) == 2


@pytest.mark.skipif(sys.platform != "win32", reason="a Windows script")
@pytest.mark.parametrize(("card", "memory", "least"), [(0, 16, 3), (16, 4, 3), (8, 16, 1), (24, 64, 0)])
def test_the_pc_check_says_what_is_too_little(tmp_path: Path, card: int, memory: int, least: int) -> None:
    facts = tmp_path / "pc.ini"
    ran = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "scripts" / "check-pc.ps1"),
         "-Card", str(card), "-Memory", str(memory), "-Facts", str(facts)],
        capture_output=True, text=True, timeout=90, check=False,
    )  # fmt: skip
    # A PC can have faults of its own, such as no virtualization, so this is the least it says.
    assert ran.returncode >= least, ran.stdout + ran.stderr
    assert ("below the minimum" in ran.stdout) == (ran.returncode == 3)
    told = facts.read_text(encoding="utf-16")
    assert f"card_gb={card}" in told and f"memory_gb={memory}" in told
