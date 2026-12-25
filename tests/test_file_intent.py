"""File-create intent detection, default sheets, and ASR slip fixes."""

from void.runtime.file_intent import (
    correct_asr,
    default_spreadsheet_args,
    requested_file_tool,
    sheet_shape,
)


def test_detects_spreadsheet_request() -> None:
    assert requested_file_tool("create a spreadsheet of 5 columns and 5 rows") == "create_spreadsheet"
    assert requested_file_tool("make me an excel file") == "create_spreadsheet"
    assert requested_file_tool("what is a spreadsheet") is None


def test_detects_sheet_and_document() -> None:
    from void.runtime.file_intent import requested_file_tools

    tools = requested_file_tools(
        "create any sort of spreadsheets or charts and a word document with downloadable links"
    )
    assert tools == ["create_spreadsheet", "create_document"]


def test_sheet_shape_rows_and_cols() -> None:
    assert sheet_shape("16 rows and 5 columns") == (16, 5)
    assert sheet_shape("five column into five rows spreadsheet".replace("five", "5")) == (5, 5)
    assert sheet_shape("5 columns and 10 rows") == (10, 5)


def test_default_sheet_matches_shape() -> None:
    args = default_spreadsheet_args("create a spreadsheet of 5 rows and 5 columns")
    assert len(args["headers"]) == 5
    assert len(args["rows"]) == 4  # header is separate; 5 rows total → 4 data


def test_asr_channel_to_chat() -> None:
    assert "chat" in correct_asr("preview it here in the channel").casefold()
    assert "channel" not in correct_asr("preview it here in the channel").casefold()
