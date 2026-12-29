"""Permissions: default deny, grant/revoke, focus policy."""

from pathlib import Path

import pytest

from void.control import access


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
