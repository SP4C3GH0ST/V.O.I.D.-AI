"""Documents the studio makes: every format opens again, says the same, and never shows a chart that misleads."""

import io
from pathlib import Path

import pytest
from docx import Document
from openpyxl import load_workbook
from pptx import Presentation

from void.studio import deck, look, make, render, sheet, site
from void.studio.story import Block, Item, chart_of, from_markdown, in_order, runs, shorter, when

BODY = """An opening line about the subject.

## Capacity

The country built **116 GW** by [November](https://example.org/a_(b)).

| Year | Solar ($ billion) |
|---|---|
| 2023 | 10 |
| 2024 | 14 |
| 2025 | 21 |

## Who does what

- **Ministry**: Sets the targets and pays for them.
- **Grid**: Carries the power.
- **Homes**: Put panels on their roofs.

## What happened

- March 2025: The rules came.
- 12 January 2024: The plan came.
- 2026: The first plant opened.
"""


@pytest.fixture(scope="module")
def story() -> object:
    made = from_markdown("Solar power in 2026", BODY, subject="solar power")
    made.stats = (Item("116 GW", "of panels each year"), Item("3", "programmes"))
    made.sources = [Item("A source", "https://example.org/a_(b)")]
    return made


@pytest.mark.parametrize("kind", ["page", "deck", "word", "sheet", "text", "markdown"])
def test_every_format_is_written_and_opens_again(tmp_path: Path, story: object, kind: str) -> None:
    path = tmp_path / "out" / f"file{make.FORMATS[kind][0]}"
    assert make.write(path, kind, story)  # type: ignore[arg-type]
    assert path.is_file() and not list(path.parent.glob("*.part"))
    page = render.render(path)
    assert "116" in page and "could not be read" not in page
    assert "http-equiv" in page or kind == "page"


def test_a_page_runs_no_foreign_code_and_loads_nothing() -> None:
    bad = "Text <script>alert(1)</script> and [a link](javascript:alert(1)).\n\n## Part <img src=x onerror=1>\n\nMore."
    page = make.build("page", from_markdown("T <b>", bad)).decode()
    assert "<script>alert" not in page and 'href="javascript' not in page and "<img src=x" not in page
    assert "Content-Security-Policy" in page
    assert "https://" not in page.split("</head>")[0]


def test_slides_hold_text_a_chart_and_notes(story: object) -> None:
    show = Presentation(io.BytesIO(deck.build(story)))  # type: ignore[arg-type]
    texts = [s.text_frame.text for slide in show.slides for s in slide.shapes if s.has_text_frame]
    assert any(getattr(s, "has_chart", False) and s.has_chart for slide in show.slides for s in slide.shapes)
    assert "Sets the targets and pays for them." in " ".join(texts)
    assert any(slide.has_notes_slide for slide in show.slides)
    assert len(show.slides) >= 6


def test_counted_slides_are_exactly_as_many(story: object) -> None:
    """The owner asked for four slides: the cover and one for each part, with the rest in the notes."""
    from dataclasses import replace

    show = Presentation(io.BytesIO(deck.build(replace(story, tight=True))))  # type: ignore[type-var, arg-type]
    slides = list(show.slides)
    assert len(slides) == 4
    notes = [s.notes_slide.notes_text_frame.text for s in slides[1:]]
    assert "116 GW" in notes[0] and "Carries the power" in notes[1]
    assert notes[2].splitlines()[-1] == "1. A source: https://example.org/a_(b)"
    assert "Sources" not in notes[1]
    assert all(any(x.has_text_frame and x.text_frame.text.strip() for x in s.shapes) for s in slides)


def test_a_part_of_words_alone_fills_its_one_slide() -> None:
    from dataclasses import replace

    body = "\n\n".join(
        f"## Part {n}\n\n" + "Tea came by ship and was sold in small boxes. " * 12 for n in (1, 2)
    )
    show = Presentation(io.BytesIO(deck.build(replace(from_markdown("Tea", body), tight=True))))
    assert len(list(show.slides)) == 3
    for slide in list(show.slides)[1:]:
        assert any("Tea came by ship" in s.text_frame.text for s in slide.shapes if s.has_text_frame)


def test_a_list_is_shared_evenly_over_slides() -> None:
    assert [len(items) for _, items in deck.shared(range(6), 5)] == [3, 3]
    assert [first for first, _ in deck.shared(range(11), 5)] == [0, 4, 7]
    assert [len(items) for _, items in deck.shared(range(4), 5)] == [4]


def test_a_chart_needs_figures_of_one_kind() -> None:
    assert chart_of(("Year", "Sales ($ billion)"), (("2023", "10"), ("2024", "12"), ("2025", "9")), "Sales")
    mixed = (("Founded", "1727"), ("Area (km\u00b2)", "27000"), ("Share (%)", "31"))
    assert chart_of(("Item", "Value"), mixed, "") is None
    assert chart_of(("Metric", "Value"), (("Plants", "12"), ("Workers", "800")), "") is None
    assert chart_of(("Name", "Role"), (("A", "Lead"), ("B", "Member")), "") is None


def test_dates_of_a_timeline_are_put_in_order() -> None:
    entries = tuple(Item(t, "x") for t in ("March 2025", "12 January 2024", "Q3 2024", "2023"))
    assert [i.title for i in in_order(entries)] == ["2023", "12 January 2024", "Q3 2024", "March 2025"]
    assert in_order((Item("Later", ""), Item("2020", "")))[0].title == "Later"
    assert when("December 4, 2026") == (2026, 12, 4) and when("soon") is None


def test_long_text_is_cut_where_it_still_reads_as_a_sentence() -> None:
    text = "The scheme pays for panels on roofs, which makes them cheaper for every household that wants one."
    assert shorter(text, 60) == "The scheme pays for panels on roofs."
    assert shorter("One sentence here. " + text, 40) == "One sentence here."
    assert len(shorter("word " * 60, 50)) <= 51


def test_links_and_bold_are_read_as_pieces() -> None:
    found = runs("A **bold [link](https://example.org)** end")
    assert any(r.bold and r.url == "https://example.org" for r in found)


def test_a_workbook_calculates_and_never_runs_a_risky_formula() -> None:
    rows: list[list[sheet.Cell]] = [
        ["Rent", "$1,200"],
        ["Food", "300"],
        ["Total", "=SUM(B2:B3)"],
        ["Bad", '=WEBSERVICE("https://evil.example")'],
    ]
    book = load_workbook(io.BytesIO(sheet.table("Budget", ["Item", "Amount"], rows)))
    ws = book.worksheets[0]
    assert ws["B2"].value == 1200 and ws["B4"].value == "=SUM(B2:B3)" and ws["B5"].data_type == "s"
    assert ws.freeze_panes == "A2"
    assert sheet.worked_out(ws)["B4"] == 1500


def test_a_word_file_uses_real_headings(story: object) -> None:
    doc = Document(io.BytesIO(make.build("word", story)))  # type: ignore[arg-type]
    names = [p.style.name for p in doc.paragraphs if p.style is not None]
    assert "Heading 1" in names and len(doc.tables) >= 1


def test_a_story_is_kept_and_read_back(tmp_path: Path, story: object) -> None:
    make.keep(tmp_path, "chat-1/../x", story, kinds=["page"])  # type: ignore[arg-type]
    assert [p.parent for p in tmp_path.rglob("*.json")] == [tmp_path / ".stories"]
    found = make.recall(tmp_path, "chat-1/../x")
    assert found is not None and found[0] == story and found[1]["kinds"] == ["page"]
    make.forget(tmp_path, "chat-1/../x")
    assert make.recall(tmp_path, "chat-1/../x") is None


def test_a_look_follows_the_words_of_the_owner() -> None:
    assert look.restyle("make it blue", "solar") == "ledger"
    assert look.LOOKS[look.restyle("a dark one please", "solar")].dark
    assert look.restyle("another style", "solar") != "solar"


def test_a_page_project_is_split_and_put_together_again(tmp_path: Path) -> None:
    css, js = "h1 { color: red }\n" * 30, "console.log('hello');\n" * 20
    page = f"<!doctype html><html><head><style>{css}</style></head><body><script>{js}</script></body></html>"
    files = site.split(page, "Game.html")
    assert set(files) == {"Game.html", "style.css", "script.js"} and "color: red" not in files["Game.html"]
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    again = render.render(tmp_path / "Game.html")
    assert "color: red" in again and "console.log" in again and "src=" not in again


def test_a_page_cannot_pull_in_files_from_elsewhere(tmp_path: Path) -> None:
    (tmp_path / "secret.css").write_text("SECRET", encoding="utf-8")
    inner = tmp_path / "in"
    inner.mkdir()
    (inner / "p.html").write_text('<link rel="stylesheet" href="../secret.css"><p>Hi</p>', encoding="utf-8")
    assert "SECRET" not in render.render(inner / "p.html")


def test_a_damaged_file_says_so(tmp_path: Path) -> None:
    (tmp_path / "x.pptx").write_bytes(b"not a deck")
    assert "could not be read" in render.render(tmp_path / "x.pptx")
    assert Block("text", text="a").text == "a"
