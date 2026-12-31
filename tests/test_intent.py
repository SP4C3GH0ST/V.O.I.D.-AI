"""Chat hub intent → tool nudges for any topic, not one-off phrases."""

import pytest

from void.runtime.intent import run_now, tool_nudge, wants_memory_write


def test_search_nudge() -> None:
    note = tool_nudge("What's the latest news on chip shortages?", has_ops=True)
    assert note and "news_search" in note


def test_agents_and_project_nudge() -> None:
    note = tool_nudge(
        "Set up three AI agents and a research project on battery recycling, run it next step",
        has_ops=True,
    )
    assert note
    assert "propose_agents" in note
    assert "create_project" in note
    assert "run_project" in note
    assert run_now("run it next step")


def test_agentic_compare_with_files() -> None:
    note = tool_nudge(
        "Do Agentec AI research on F1 and MotoGP and compare them, create spreadsheets and a word document, "
        "show everything in chat with downloadable links",
        has_ops=True,
    )
    assert note
    assert "propose_agents" in note
    assert "web_search" in note
    assert "create_spreadsheet" in note
    assert "create_document" in note


def test_memory_nudge() -> None:
    note = tool_nudge("Remember that I prefer dark mode", has_ops=True)
    assert note and "remember" in note


def test_workflows_list() -> None:
    note = tool_nudge("List my workflows", has_ops=True)
    assert note and "list_workflows" in note


def test_small_talk_no_nudge() -> None:
    assert tool_nudge("How are you?", has_ops=True) is None


@pytest.mark.parametrize(
    "text", ["Call me Captain", "address me as doctor", "My name is Robin", "refer to me as boss"]
)
def test_a_name_to_be_called_by_is_remembered(text: str) -> None:
    assert wants_memory_write(text)
    assert "`remember`" in (tool_nudge(text, has_ops=True) or "")


@pytest.mark.parametrize(
    "text", ["call me later", "Call me back when it is done", "call me a taxi", "call me at noon"]
)
def test_a_phone_call_is_not_a_name(text: str) -> None:
    assert not wants_memory_write(text)


@pytest.mark.parametrize(
    "text",
    [
        "Forget that I like jazz",
        "delete the memory about my car",
        "forget what I told you",
        "unlearn my address",
    ],
)
def test_forgetting_is_never_saved_as_a_new_memory(text: str) -> None:
    assert not wants_memory_write(text)
    note = tool_nudge(text, has_ops=True) or ""
    if "forget_memory" not in note:
        pytest.fail(note or "no nudge")
    assert "Call `remember`" not in note
