"""Forced open_app when the owner says open/launch an installed program."""

from void.runtime.app_intent import requested_app_name


def test_open_steam_and_ski_are_detected() -> None:
    assert requested_app_name("Open Steam. I love you.") == "Steam"
    assert requested_app_name("Open ski.") == "ski"
    assert requested_app_name("launch Spotify please") == "Spotify"


def test_youtube_and_chrome_are_not_open_app() -> None:
    assert requested_app_name("Open YouTube and play a video") is None
    assert requested_app_name("Play a video on YouTube") is None
    assert requested_app_name("Open it on Chrome.") is None
