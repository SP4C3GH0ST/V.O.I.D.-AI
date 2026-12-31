"""Permissions: default deny, grant/revoke, focus policy."""

from pathlib import Path
from typing import Any

import pytest

from void.control import access, app_groups, apps


def test_may_open_requires_grant(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(access, "_path", lambda: tmp_path / "access-grants.json")
    assert access.may_open("Steam")[0] is False
    access.grant("Steam", forever=True)
    assert access.is_granted("Steam")
    assert access.may_open("Steam")[0] is True
    assert access.revoke("Steam") is True
    assert access.may_open("Steam")[0] is False


def test_should_focus_only_when_asked() -> None:
    assert access.should_focus("Open Steam") is False
    assert access.should_focus("Open Steam and bring it to the front") is True
    assert access.should_focus("focus Spotify") is True


def test_every_app_has_a_kind_and_the_unknown_are_shown_as_other() -> None:
    kinds = {g["id"]: g["label"] for g in app_groups.groups()}
    assert list(kinds.values())[:3] == ["Everyday apps", "Lifestyle apps", "Browsers"]
    assert list(kinds.values())[-1] == "Other apps"
    expected = {
        "Notepad": "everyday",
        "WhatsApp": "lifestyle",
        "Google Chrome": "browsers",
        "Microsoft Edge": "browsers",
        "Word": "work",
        "Audacity": "create",
        "Steam": "games",
        "Visual Studio Code": "code",
        "Registry Editor": "system",
        "Narrator": "access",
        "Some Garden Planner": "other",
    }
    assert {name: app_groups.group_of(name) for name in expected} == expected
    # Names that say nothing are told by where the app is.
    assert app_groups.group_of("Moonlit Farm", r"D:\Steam\steamapps\common\farm\farm.exe") == "games"
    assert app_groups.group_of("Odd Tool", r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\odd.exe") == "system"


def test_the_list_gives_each_app_its_kind(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(access, "_path", lambda: tmp_path / "access-grants.json")
    monkeypatch.setattr(apps, "installed", lambda: {"Notepad": "n", "Garden Planner": "g"})
    access.grant("Old Game Launcher")
    found = access.list_installed_with_access()
    rows: list[dict[str, Any]] = found["apps"]
    assert {r["name"]: r["group"] for r in rows} == {
        "Notepad": "everyday",
        "Garden Planner": "other",
        "Old Game Launcher": "other",
    }
    assert {r["group"] for r in rows} <= {g["id"] for g in found["groups"]}
