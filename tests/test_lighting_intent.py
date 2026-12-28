"""Lighting stays on GREENTEK — never Chrome / YouTube."""

from void.runtime.assistant import _unfinished
from void.runtime.intent import is_local_pc_work, needs_browser_open, wants_memory_write
from void.runtime.site_intent import requested_site_action


def test_warm_lighting_is_local_not_browser() -> None:
    ask = "I want you to change it to a warm lighting"
    assert is_local_pc_work(ask)
    assert not needs_browser_open(ask)
    assert requested_site_action(ask) is None


def test_search_web_for_warm_lighting_does_not_open_youtube() -> None:
    ask = "Search on the web and give me a good dynamic warm lighting."
    assert is_local_pc_work(ask)
    assert not needs_browser_open(ask)
    assert requested_site_action(ask) is None


def test_warm_unfinished_requires_greentek_report() -> None:
    ask = "put it to some dynamic warm lighting"
    assert "GREENTEK" in (_unfinished(ask, []) or "")
    after_see = _unfinished(ask, ["screen_see() → OK: Looked at the screen"])
    assert after_see is not None and "warm" in after_see.lower()
    # Game mode with warm bit / saved theme is NOT done.
    assert _unfinished(ask, ["screen_see() → OK: GREENTEK reports mode game, warm"]) is not None
    assert (
        _unfinished(
            ask,
            ["screen_see() → OK: GREENTEK reports mode game, saved theme autumn, warm"],
        )
        is not None
    )
    done = _unfinished(
        ask,
        [
            "screen_see() → OK: Looked at the screen",
            "screen_click_at() → OK: Clicked the control.",
            "screen_see() → OK: GREENTEK reports theme autumn, warm",
        ],
    )
    assert done is None


def test_autumn_while_on_game_is_not_done() -> None:
    ask = "change the lighting to autumn"
    stuck = _unfinished(
        ask,
        ["screen_see() → OK: GREENTEK reports mode game, saved theme autumn, warm"],
    )
    assert stuck is not None
    assert "autumn" in stuck.lower() or "dynamic" in stuck.lower()
    assert (
        _unfinished(ask, ["screen_see() → OK: GREENTEK reports theme autumn, warm"]) is None
    )


def test_music_and_summer_are_both_jobs() -> None:
    ask = (
        "open YouTube Music and play Rufus Du Sol Inner Bloom on it "
        "and change the lighting to summer in the dynamic theme"
    )
    assert is_local_pc_work(ask)
    action = requested_site_action(ask)
    assert action is not None
    assert action.site == "music.youtube.com"
    assert action.play
    assert action.query and "innerbloom" in action.query.lower().replace(" ", "")
    done = _unfinished(
        ask,
        ["set_lighting() → OK: GREENTEK reports theme summer, warm"],
    )
    assert done is None


def test_chatgpt_tile_theme_is_not_lighting() -> None:
    ask = "create a new tile that looks like ChatGPT and match the theme of ChatGPT"
    assert "GREENTEK" not in (_unfinished(ask, []) or "")
    assert "set_lighting" not in (_unfinished(ask, []) or "")


def test_correction_wants_memory_write() -> None:
    assert wants_memory_write("That's wrong — I want warm lighting not cinema")
    assert wants_memory_write("Remember I prefer short discreet summaries")
    assert not wants_memory_write("What do you remember about me?")
