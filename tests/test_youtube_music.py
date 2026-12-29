"""YouTube Music stays on music.youtube.com — never youtube.com watch loops."""

from pathlib import Path

from void.control.browser import (
    Item,
    Page,
    best_music_target,
    music_playing,
    normalize_music_query,
    player_track,
    site_for,
)
from void.runtime.app_intent import requested_app_name
from void.runtime.site_intent import requested_site_action
from void.runtime.toolbox import Toolbox


def _page(items: list[tuple[str, str]], tabs: list[str] | None = None, title: str = "YouTube Music") -> Page:
    return Page(
        title=title,
        url="https://music.youtube.com/search?q=Innerbloom",
        items=[Item(i + 1, role, name, None) for i, (role, name) in enumerate(items)],
        tabs=tabs or ["YouTube Music"],
    )


def test_youtube_music_site_and_query() -> None:
    ask = "play Don't They Know It's the End of the World on YouTube Music"
    assert site_for(ask) == "music.youtube.com"
    action = requested_site_action(ask)
    assert action is not None
    assert action.site == "music.youtube.com"
    assert action.play
    assert action.query and "end of the world" in action.query.lower()


def test_youtube_music_prefers_app_name() -> None:
    ask = "play calm music on YouTube Music"
    assert requested_app_name(ask) == "YouTube Music"


def test_site_coerces_youtube_com_to_music(tmp_path: Path) -> None:
    ask = "play Don't They Know It's the End of the World on YouTube Music"
    box = Toolbox(tmp_path, ask)
    assert box._site({"site": "youtube.com"}, required=True) == "music.youtube.com"
    assert box._site({"site": "music.youtube.com"}, required=True) == "music.youtube.com"


def test_open_website_refuses_youtube_watch_for_music(tmp_path: Path) -> None:
    ask = "play a song on YouTube Music"
    box = Toolbox(tmp_path, ask)
    result = box.run("open_website", {"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"})
    assert not result.verified
    assert "music" in result.for_model.casefold() or "music" in result.summary.casefold()


def test_asr_rufus_dussault_inner_bloom_is_the_real_track() -> None:
    ask = "Can you open YouTube music and play Rufus Dussault's Inner Bloom?"
    action = requested_site_action(ask)
    assert action is not None and action.play
    assert action.query is not None
    assert "innerbloom" in action.query.casefold()
    assert "du sol" in action.query.casefold()
    assert normalize_music_query("Rufus Dussault's Inner Bloom") == "Rufus Du Sol Innerbloom"
    assert normalize_music_query("Michael Kiva Nuka's Hero") == "Michael Kiwanuka Hero"


def test_play_picks_the_song_button_not_the_artist_or_a_remix() -> None:
    page = _page(
        [
            ("button", "Play"),
            ("link", "Liked Music Pinned Auto playlist Play"),
            ("link", "RUFUS DU SOL"),
            ("button", "Play RUFUS DU SOL"),
            ("button", "Play Innerbloom (Remix) - RUFUS DU SOL"),
            ("button", "Play Innerbloom - RÜFÜS DU SOL"),
            ("link", "Innerbloom"),
            ("button", "Play Innerbloom - Weir"),
        ]
    )
    target = best_music_target(page, "Rufus Du Sol Innerbloom")
    assert target is not None
    assert target.name == "Play Innerbloom - RÜFÜS DU SOL"


def test_play_prefers_the_song_over_the_video() -> None:
    page = _page(
        [
            ("button", "Play Innerbloom (Official Video) - RÜFÜS DU SOL"),
            ("button", "Play Innerbloom - RÜFÜS DU SOL"),
            ("link", "Innerbloom Video"),
        ]
    )
    target = best_music_target(page, "Rufus Du Sol Innerbloom")
    assert target is not None
    assert "video" not in target.name.lower()
    assert target.name == "Play Innerbloom - RÜFÜS DU SOL"


def test_play_matches_kiwanuka_when_speech_splits_the_name() -> None:
    page = _page(
        [
            ("button", "Play Cold Little Heart - Michael Kiwanuka"),
            ("button", "Play Hero - Michael Kiwanuka"),
            ("button", "Play Hero (Intro) - Michael Kiwanuka"),
        ]
    )
    target = best_music_target(page, "Michael Kiva Nuka's Hero")
    assert target is not None
    assert target.name == "Play Hero - Michael Kiwanuka"


def test_other_song_playing_is_not_innerbloom() -> None:
    page = _page(
        [
            ("button", "Previous"),
            ("button", "Pause"),
            ("button", "Next"),
            ("link", "Arctic Monkeys"),
            ("link", "Do I Wanna Know?"),
        ],
        tabs=["YouTube Music - Audio playing"],
    )
    assert player_track(page) == "Arctic Monkeys Do I Wanna Know?"
    assert not music_playing(page, "Rufus Du Sol Innerbloom")


def test_innerbloom_counts_as_playing_only_on_that_track() -> None:
    page = _page(
        [
            ("button", "Previous"),
            ("button", "Pause"),
            ("button", "Next"),
            ("link", "RÜFÜS DU SOL"),
            ("link", "Innerbloom"),
        ],
        tabs=["YouTube Music - Audio playing"],
    )
    assert music_playing(page, "Rufus Du Sol Innerbloom")


def test_pause_row_and_truncated_player_title_count_as_innerbloom() -> None:
    paused = _page(
        [
            ("button", "Pause Innerbloom - RÜFÜS DU SOL"),
            ("button", "Previous"),
            ("button", "Pause"),
            ("button", "Next"),
            ("link", "RÜFÜS DU SOL"),
            ("link", "Bloom"),
        ],
        tabs=["YouTube Music - Audio playing"],
    )
    assert music_playing(paused, "Rufus Du Sol Innerbloom")
    truncated = _page(
        [
            ("button", "Previous"),
            ("button", "Pause"),
            ("button", "Next"),
            ("link", "RÜFÜS DU SOL"),
            ("link", "Bloom"),
        ],
        tabs=["YouTube Music - Audio playing"],
    )
    assert music_playing(truncated, "Rufus Du Sol Innerbloom")
