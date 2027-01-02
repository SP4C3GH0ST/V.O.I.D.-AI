from void.runtime.pc_intent import requested_close, requested_edge_search


def test_close_settings() -> None:
    assert requested_close("Can you close the settings app that is open?") == "settings"
    assert requested_close("Open Settings") is None


def test_edge_search_query() -> None:
    assert (
        requested_edge_search("Could you open Microsoft Edge and on it search old lighthouse pictures?")
        == "old lighthouse pictures"
    )
    assert requested_edge_search("Open Chrome and search cats") is None
