"""Which app to search in, what for, and in which window."""

from __future__ import annotations

import pytest

from void.runtime.app_search import HERE, NEW, as_request, place_of, requested_app_search

INSTALLED = {
    "microsoft store": "Microsoft Store",
    "store": "Microsoft Store",
    "spotify": "Spotify",
    "obsidian": "Obsidian",
    "file explorer": "File Explorer",
    "discord": "Discord",
}


def resolve(name: str) -> str | None:
    return INSTALLED.get(name.casefold())


@pytest.mark.parametrize(
    ("said", "app", "queries", "place"),
    [
        ("open microsoft store and search adobe", "Microsoft Store", ("adobe",), None),
        ("Open the Microsoft Store and search for Adobe or something", "Microsoft Store", ("Adobe",), None),
        (
            "search for photoshop or gimp in the microsoft store",
            "Microsoft Store",
            ("photoshop", "gimp"),
            None,
        ),
        ("search the Microsoft Store for a pdf reader please", "Microsoft Store", ("a pdf reader",), None),
        ("can you look up jazz playlists on spotify for me", "Spotify", ("jazz playlists",), None),
        ("find my meeting notes in obsidian", "Obsidian", ("my meeting notes",), None),
        (
            "go to microsoft store, then look for whatsapp and install it",
            "Microsoft Store",
            ("whatsapp",),
            None,
        ),
        ("search adobe in the microsoft store in the open window", "Microsoft Store", ("adobe",), HERE),
        ("open microsoft store in a new window and search for adobe", "Microsoft Store", ("adobe",), NEW),
    ],
)
def test_an_in_app_search_is_understood(
    said: str, app: str, queries: tuple[str, ...], place: str | None
) -> None:
    found = requested_app_search(said, resolve)
    assert found is not None, said
    assert (found.app, found.queries, found.place) == (app, queries, place)


@pytest.mark.parametrize(
    "said",
    [
        "search the web for microsoft store prices",
        "search youtube for lo-fi",
        "find cheap flights in italy",
        "open microsoft store",
        "search for it in the microsoft store",
        "look at my downloads folder for the invoice",
        "search google for adobe",
        "what is the microsoft store",
        "play jazz on spotify",
        "search my memory for the wifi name",
    ],
)
def test_other_requests_keep_their_own_route(said: str) -> None:
    assert requested_app_search(said, resolve) is None


@pytest.mark.parametrize("place", [HERE, NEW])
def test_the_chosen_window_survives_the_round_trip(place: str) -> None:
    first = requested_app_search(
        "open microsoft store and search photoshop or gimp and open the first", resolve
    )
    assert first is not None and first.then
    again = requested_app_search(as_request(first, place), resolve)
    assert again is not None
    assert (again.app, again.queries, again.place) == (first.app, first.queries, place)


@pytest.mark.parametrize(
    ("said", "place"),
    [
        ("use the open one", HERE),
        ("the one that's already open", HERE),
        ("the current window please", HERE),
        ("open a new one", NEW),
        ("in a separate window", NEW),
        ("a new tab", NEW),
        ("whatever", None),
    ],
)
def test_the_answer_names_a_window(said: str, place: str | None) -> None:
    assert place_of(said) == place
