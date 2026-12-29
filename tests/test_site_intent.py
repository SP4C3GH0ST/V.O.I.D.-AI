from void.control.browser import search_url, site_for
from void.runtime.site_intent import looks_like_title, requested_site_action


def test_site_names_resolve() -> None:
    assert site_for("open jio hotstar") == "hotstar.com"
    assert site_for("play it on YouTube Music") == "music.youtube.com"
    assert site_for("search netflix") == "netflix.com"
    assert site_for("open ChatGPT") == "chatgpt.com"
    assert site_for("what is the weather") is None
    assert (
        search_url("hotstar.com", "harry potter")
        == "https://www.hotstar.com/in/explore?search_query=harry+potter"
    )


def test_search_and_play_on_a_named_site() -> None:
    a = requested_site_action(
        "I want you to open Google Chrome and open Jio Hotstar on it and play the Harry Potter TV series right now."
    )
    assert a is not None and a.site == "hotstar.com" and a.play
    assert a.query is not None and "harry potter" in a.query.lower()
    b = requested_site_action("Search for Harry Potter on Jio Hotstar")
    assert b is not None and b.site == "hotstar.com" and b.query == "Harry Potter" and not b.play


def test_pronoun_follow_up_keeps_the_site_but_leaves_the_title_to_the_model() -> None:
    history = [{"role": "user", "content": "Open Jio Hotstar and play the Harry Potter series"}]
    a = requested_site_action("You did not search for it. Search for it on the platform.", history)
    assert a is not None and a.site == "hotstar.com" and a.query is None


def test_not_a_site_task() -> None:
    assert requested_site_action("What is the capital of France?") is None
    assert requested_site_action("search the news about F1") is None


def test_a_tile_or_store_request_is_not_a_youtube_task() -> None:
    tile = "edit the Spotify tile on tile board and match the YouTube and the play, pause tiles"
    assert requested_site_action(tile) is None
    history = [{"role": "user", "content": tile}]
    assert requested_site_action("search for any car games that are available?", history) is None
    store = "Can you open the Microsoft Store and search for any car games that are available?"
    assert requested_site_action(store, history) is None


def test_chatgpt_app_is_not_the_browser() -> None:
    assert requested_site_action("Open the ChatGPT app and search Just say hello from VOID") is None
    assert requested_site_action("Open ChatGPT and write hello from VOID") is None
    site = requested_site_action("Open chatgpt.com in Chrome and write hello from VOID")
    assert site is not None and site.site == "chatgpt.com"


def test_a_complaint_does_not_search_the_pasted_chat() -> None:
    complaint = (
        "DID NOT PLAY MUSIC INSTEAD SEARCHED THIS Can you create an artifact like a proper, "
        "colorful website about Formula 1. Run it right here."
    )
    history = [{"role": "user", "content": "play Michael Kiva Nuka's Hero on YouTube Music"}]
    action = requested_site_action(complaint, history)
    assert action is not None
    assert action.site == "music.youtube.com"
    assert action.query is not None
    assert "kiwanuka" in action.query.lower()
    assert "hero" in action.query.lower()
    assert "artifact" not in action.query.lower()
    assert "formula" not in action.query.lower()


def test_play_keeps_the_song_title() -> None:
    action = requested_site_action("play Michael Kiva Nuka's Hero on YouTube Music")
    assert action is not None and action.play
    assert action.query is not None and "hero" in action.query.lower()
    assert "kiwanuka" in action.query.lower()
    assert "youtube" not in action.query.lower()


def test_spotify_app_is_not_the_browser() -> None:
    assert requested_site_action("Open Spotify and search for Rufus Du Sol") is None
    assert requested_site_action("play calm music on Spotify") is None
    history = [{"role": "user", "content": "Open Spotify and search Rufus Du Sol"}]
    assert requested_site_action("search for it again", history) is None
    site = requested_site_action("Open open.spotify.com in Chrome and search Rufus Du Sol")
    assert site is not None and site.site == "open.spotify.com"


def test_leftover_artifact_chat_is_not_a_song_title() -> None:
    dump = (
        "Can you create an artifact like a proper, colorful, very deep, structured and very "
        "designer website? The webpage should be about Formula 1."
    )
    assert not looks_like_title(dump)
    assert looks_like_title("Innerbloom by Rufus Du Sol")
    assert looks_like_title("Rufus Du Sol Innerbloom")
