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
    assert requested_app_name("List my open windows and notifications") is None
    assert (
        requested_app_name(
            "Can you create a website about Formula 1? I want to see the artifact right here. Run it right here."
        )
        is None
    )


def test_spotify_search_and_play_use_the_app() -> None:
    assert requested_app_name("Open Spotify and search for Rufus Du Sol") == "Spotify"
    assert requested_app_name("search for Rufus Du Sol on Spotify") == "Spotify"
    assert requested_app_name("play calm music on Spotify") == "Spotify"
    assert requested_app_name("search Rufus on open.spotify.com in Chrome") is None
