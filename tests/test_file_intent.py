"""File-create intent detection and ASR slip fixes."""

from void.runtime.file_intent import (
    correct_asr,
    requested_file_tool,
    requested_file_tools,
    wants_page,
    wants_run,
)
from void.runtime.page_design import as_page, extract_html


def test_detects_spreadsheet_request() -> None:
    assert requested_file_tool("create a spreadsheet of 5 columns and 5 rows") == "create_spreadsheet"
    assert requested_file_tool("make me an excel file") == "create_spreadsheet"
    assert requested_file_tool("what is a spreadsheet") is None


def test_a_webpage_is_recognised_and_stays_html() -> None:
    ask = (
        "create a Python code and run it right here on chat. "
        "create a small website, a webpage, and I want to see the output of the webpage right here on the chat"
    )
    assert requested_file_tools(ask) == ["create_note"]
    assert wants_page(ask) and not wants_run(ask)
    assert extract_html("Here:\n```html\n<!DOCTYPE html><html><body>Hi</body></html>\n```").startswith(
        "<!DOCTYPE html>"
    )
    assert "<pre>1 &lt; 2</pre>" in as_page("1 < 2")


def test_code_in_chat_forces_create_note() -> None:
    from void.runtime.intent import forbids_opening, needs_browser_open

    ask = (
        "Can you create a basic working code for me right here in the chat? "
        "Do not open any app. I want the entire code right here in the chat."
    )
    assert requested_file_tools(ask) == ["create_note"]
    assert forbids_opening(ask)
    assert not needs_browser_open(ask)


def test_detects_sheet_and_document() -> None:
    tools = requested_file_tools(
        "create any sort of spreadsheets or charts and a word document with downloadable links"
    )
    assert tools == ["create_spreadsheet", "create_document"]


def test_asr_channel_to_chat() -> None:
    assert "chat" in correct_asr("preview it here in the channel").casefold()
    assert "channel" not in correct_asr("preview it here in the channel").casefold()
