"""Tool-argument repair for local-model JSON mistakes."""

from void.runtime.tool_args import parse_tool_args


def test_parse_dict_passthrough() -> None:
    assert parse_tool_args({"filename": "budget"}) == {"filename": "budget"}


def test_parse_valid_json_string() -> None:
    raw = '{"filename": "budget", "headers": ["Item"], "rows": [["Rent"]]}'
    assert parse_tool_args(raw)["filename"] == "budget"


def test_repair_bare_formula() -> None:
    raw = '{"filename": "b", "headers": ["A", "B"], "rows": [["Total", =SUM(B2:B4)]]}'
    parsed = parse_tool_args(raw)
    assert parsed["rows"][0][1] == "=SUM(B2:B4)"


def test_repair_bare_cell_formula() -> None:
    raw = '{"filename": "b", "headers": ["A", "B"], "rows": [["Net", =B2-B3]]}'
    parsed = parse_tool_args(raw)
    assert parsed["rows"][0][1] == "=B2-B3"


def test_repair_trailing_comma() -> None:
    raw = '{"filename": "n", "headers": ["A"], "rows": [["1"]],}'
    assert parse_tool_args(raw)["filename"] == "n"


def test_empty_on_garbage() -> None:
    assert parse_tool_args("not json at all =SUM(") == {}
