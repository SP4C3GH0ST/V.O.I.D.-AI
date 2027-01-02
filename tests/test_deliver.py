"""What counts as a request for a document, and what VOID says when it cannot make one."""

import json
from pathlib import Path
from typing import Any

import pytest

from void.runtime import deliver, pages
from void.runtime.base import Completed, ToolFinished
from void.runtime.deliver import CLAIM, order, topic, wants_program, with_topic
from void.runtime.toolbox import ToolResult
from void.runtime.writer import (
    Page,
    Writer,
    Written,
    cited,
    days_in,
    misplaced,
    story_of,
    tidy,
    unsupported,
    without,
)
from void.studio import pdf, tryout
from void.studio.story import Item


@pytest.mark.parametrize(
    ("text", "kinds"),
    [
        ("Create a report on the last 5 days of big tech news as an artifact", ("page",)),
        ("make me a ppt on solar policy", ("deck",)),
        ("i want a detailed word document and pdf about electric cars", ("word", "pdf")),
        ("can you make a presentation about cats", ("deck",)),
        ("give me a report on Tesla", ("page",)),
        ("create a document about trees", ("word",)),
        ("generate a txt file with tips for sleep", ("text",)),
        ("create an excel and a word doc comparing F1 and MotoGP", ("sheet", "word")),
    ],
)
def test_a_document_is_recognised_with_its_formats(text: str, kinds: tuple[str, ...]) -> None:
    wanted = order(text)
    assert wanted is not None and wanted.kinds == kinds and not wanted.again


@pytest.mark.parametrize(
    "text",
    [
        "what is a pdf",
        "how do I make a ppt",
        "open the ppt",
        "read this pdf and tell me what it says",
        "make a summary of this pdf",
        "make a budget spreadsheet with 5 rows",
        "every monday make a report on solar",
        "open word and write hello",
        "create an artifact of a snake game",
        "write a python script that sorts a list",
        "tell me about the news",
        "move the pdf to my desktop",
        "play some music",
    ],
)
def test_other_requests_are_left_alone(text: str) -> None:
    assert order(text) is None


def test_a_site_is_a_page_to_read_and_a_game_is_a_program() -> None:
    assert deliver.is_site("make a website about formula 1 as an artifact")
    assert not deliver.is_site("make a web page with a tip calculator as an artifact")
    assert not deliver.is_site("create an artifact of a snake game")


@pytest.mark.parametrize(
    "tool",
    [
        "a stopwatch: start, stop and reset",
        "a countdown to New Year",
        "a counter with two buttons",
        "a checklist",
    ],
)
def test_a_page_with_a_small_tool_is_a_program(tool: str) -> None:
    """It is judged by whether it works, and not by how much it says."""
    assert not deliver.is_site(f"Make a web page with {tool}.")


def test_a_number_of_slides_is_kept() -> None:
    def slides(text: str) -> int:
        found = order(text)
        assert found is not None
        return found.slides

    assert slides("Make five slides about the history of tea.") == 5
    assert slides("make a 7-slide presentation on volcanoes") in (0, 7)
    assert slides("make a presentation on volcanoes") == 0
    assert slides("make 5 slides and a word document about tea") == 0


def test_follow_ups_are_about_the_document_before() -> None:
    def again(text: str) -> tuple[Any, ...] | None:
        o = order(text, had_document=True)
        return (o.kinds, o.again, o.change, o.restyle) if o else None

    assert again("now make it a ppt too") == (("deck",), True, False, False)
    assert again("Also as PDF") == (("pdf",), True, False, False)
    assert again("make it shorter") == ((), True, True, False)
    assert again("make the slides dark") == ((), True, False, True)
    assert again("add a section on costs") == ((), True, True, False)
    assert again("make another report on cars") == (("page",), False, False, False)
    for other in ("change the volume to 50", "make the lights blue", "open it", "thanks, it looks good"):
        assert again(other) is None, other


def test_programs_and_topics() -> None:
    assert wants_program("create an artifact of a snake game") and not wants_program("make a report on games")
    assert topic("make me a ppt") == "" and topic("make me a ppt about coffee") == "coffee"
    asked = [
        {"role": "user", "content": "make me a ppt"},
        {"role": "assistant", "content": "What should it be about?"},
    ]
    assert with_topic("coffee", asked) == "make me a ppt about coffee"
    assert with_topic("coffee", asked[:1]) == "coffee"


def test_a_claim_about_a_file_is_noticed() -> None:
    assert CLAIM.search("I have created an artifact with the report.")
    assert CLAIM.search("The PDF is ready.")
    assert not CLAIM.search("A PDF is a file format.") and not CLAIM.search("I have opened Spotify.")


def test_figures_without_a_source_are_taken_out() -> None:
    pages_ = [
        Page("A", "https://a.example", "Sales were 40% in 2025"),
        Page("B", "https://b.example", "It cost $12"),
    ]
    assert unsupported("It rose 77% to 40% [1].", {"40", "2025"}) == ["77"]
    assert (
        misplaced("Sales rose 40% [2].", pages_) == ["40"] and misplaced("Sales rose 40% [1].", pages_) == []
    )
    table = "Text.\n\n| Name | Value |\n|---|---|\n| A | 12.5 |\n| B | 99.1 |\n| C | 13 |"
    assert without(table, ["99.1"]).count("\n|") == 4 and "| Name | Value |" in without(table, ["99.1"])
    assert "|" not in without(table, ["99.1", "13"])
    assert without("- **Cost**: It is 77. It is old.", ["77"]) == "- **Cost**: It is old."


def test_citations_are_numbered_in_the_order_of_use() -> None:
    doc = Written(
        "r", "T", parts=[], pages=[Page("A", "https://a.example", ""), Page("B", "https://b.example", "")]
    )
    doc.parts = [Item("One", "First [2]. Then [1, 2]. See [x](https://made-up.example).")]
    text, used = cited(doc)
    assert "[1](https://b.example)" in text and "[2](https://a.example)" in text and "made-up" not in text
    assert [i.title for i in used] == ["B", "A"]
    assert Written.load(json.loads(json.dumps(doc.dump()))) == doc
    assert story_of(doc).sources == used


def test_replies_are_tidied() -> None:
    assert tidy("<think>hm</think>Here is the section:\n\n## Cost\n\nIt is high.", "Cost") == "It is high."
    assert tidy("It is high. It will", "Cost") == "It is high."


def test_how_far_back_news_goes() -> None:
    assert days_in("news of the last 5 days") == 5 and days_in("this week's news") == 7
    assert days_in("today's headlines") == 1 and days_in("the history of coffee") == 0


async def _made(tmp_path: Path, text: str, found: bool = True) -> list[Any]:
    async def ask(messages: list[dict[str, Any]], form: dict[str, Any] | None, _most: int) -> str:
        asked = messages[-1]["content"]
        if form is None:
            return "Coffee came from Ethiopia in 1450 [1]. It costs 999 dollars [1]."
        if "kicker" in form["properties"] and "facts" in form["properties"]:
            return json.dumps(
                {
                    "title": "Coffee",
                    "kicker": "Guide",
                    "facts": True,
                    "articles": [],
                    "searches": ["coffee"],
                    "news": [],
                    "days": 0,
                }
            )
        if "parts" in form["properties"]:
            return json.dumps(
                {
                    "title": "How Coffee Spread",
                    "parts": [{"title": "Origins", "about": "Where", "form": "prose"}],
                }
            )
        assert "Fill in this form" in asked
        return json.dumps({"subtitle": "", "figures": []})

    def run(tool: str, args: dict[str, Any]) -> ToolResult:
        if not found:
            return ToolResult("no answer", False, "FAILED")
        if tool == "web_search":
            return ToolResult(
                "1 result", True, "Web results:\n\n[1] Coffee history\nhttps://c.example/a\nCoffee in 1450"
            )
        page = "Coffee grew wild in Ethiopia. " * 20 + "It reached Yemen in 1450."
        return ToolResult(
            "Read",
            True,
            f"Page text:\n\n{page}",
            {"sources": [{"title": "Coffee history", "url": args["url"]}]},
        )

    wanted = order(text)
    assert wanted is not None
    return [
        c
        async for c in deliver.deliver(
            wanted, text, ask=ask, run=run, workspace=tmp_path, key="chat-1", history=[]
        )
    ]


async def test_a_document_is_researched_written_and_saved(tmp_path: Path) -> None:
    chunks = await _made(tmp_path, "make a word document and an artifact about coffee")
    files = [c for c in chunks if isinstance(c, ToolFinished) and c.detail.get("file")]
    assert [f.verified for f in files] == [True, True]
    assert all((tmp_path / f.detail["file"]["path"]).is_file() for f in files)
    said = chunks[-1]
    assert isinstance(said, Completed) and "How Coffee Spread" in said.text and "Word document" in said.text
    kept = deliver.kept(tmp_path, "chat-1", [{"role": "assistant", "content": said.text}])
    assert kept is not None and "999" not in kept.doc.parts[0].text and "1450" in kept.doc.parts[0].text
    assert deliver.kept(tmp_path, "chat-1", [{"role": "assistant", "content": "Something else"}]) is None


async def test_without_sources_no_file_is_made_and_that_is_said(tmp_path: Path) -> None:
    chunks = await _made(tmp_path, "make a report about coffee", found=False)
    assert isinstance(chunks[-1], Completed) and "I made no file" in chunks[-1].text
    assert not any(isinstance(c, ToolFinished) and c.detail.get("file") for c in chunks)


async def test_a_page_with_faults_is_mended(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        tryout, "problems", lambda html: ["script error: x is not defined"] if "BAD" in html else []
    )
    style = "<style>" + "a{color:red}" * 60 + "</style>"
    script = "<script>" + "let a = 1;" * 60 + "</script>"
    replies = [
        f"<!doctype html><html><head><title>{n}</title>{style}</head><body>{n}{script}</body></html>"
        for n in ("BAD", "Snake")
    ]
    asked: list[str] = []

    async def speak(messages: list[dict[str, Any]], _options: dict[str, Any]) -> Any:
        asked.append(messages[-1]["content"])
        yield replies[len(asked) - 1]

    made = [p async for p in pages.write(speak, "a snake game", program=True)]
    page = made[-1]
    assert isinstance(page, pages.Page) and page.title == "Snake" and not page.problems
    assert "x is not defined" in asked[1]
    path = pages.save(tmp_path, page)
    assert sorted(p.name for p in path.parent.iterdir()) == ["Snake.html", "script.js", "style.css"]
    pages.keep(tmp_path, "chat-1", path, program=True)
    assert pages.kept(tmp_path, "chat-1") == (path, True)
    assert pages.save(tmp_path, page, path) == path and pages.save(tmp_path, page) != path


def test_mending_a_page_does_not_load_the_model_anew() -> None:
    usual = 12_288
    for page in (2_000, 3_500, 4_600):
        most, needs = pages._room(900 + page, page, usual)
        assert needs <= usual and most > page * 1.15
    assert pages._room(900, 0, usual) == (8_400, 9_500)
    assert pages._room(5_000, 0, usual) == (7_088, usual), "a page with facts to use"
    most, needs = pages._room(8_500, 7_600, usual)
    assert most > 7_600 * 1.15 or most == 8_400
    assert needs > usual, "only a page that would be cut off gets a longer conversation"


def test_wishes_about_a_page() -> None:
    assert pages.wants_change("make the snake faster") and pages.wants_change("the score is not counting")
    assert not pages.wants_change("make it louder, the volume is low") and not pages.wants_change(
        "how are you"
    )


async def test_only_the_named_part_is_changed() -> None:
    async def ask(_m: list[dict[str, Any]], form: dict[str, Any] | None, _most: int) -> str:
        if form is None:
            return "New words."
        if "changes" in form["properties"]:
            change = {"part": "One", "action": "rewrite", "what": "shorter", "form": "prose"}
            gone = {"part": "Three", "action": "remove", "what": "", "form": "prose"}
            return json.dumps({"title": "T", "changes": [change, gone], "searches": []})
        return json.dumps({"subtitle": "", "figures": []})

    doc = Written("r", "T", parts=[Item(n, f"Text {n}.") for n in ("One", "Two", "Three")], facts=False)
    writer = Writer(ask, lambda _t, _a: None)
    assert [s async for s in writer.revise(doc, "shorten the first part and drop the third")]
    assert [(i.title, i.text) for i in doc.parts] == [("One", "New words."), ("Two", "Text Two.")]


def test_the_try_out_is_read_in_plain_words() -> None:
    told = {
        "wide": {"wrong": ["x is not defined"], "over": 0, "edge": ["Title"], "seen": 9, "drawn": 0},
        "narrow": {"over": 90},
    }
    dom = f'<html data-void-tried="{json.dumps(told).replace(chr(34), "&quot;")}">'
    found = tryout.read(dom)
    assert len(found) == 3 and found[0] == "script error: x is not defined" and "90" in found[1]
    assert tryout.read("<html>") == []


@pytest.mark.skipif(pdf.browser() is None, reason="no browser on this PC")
def test_faint_text_is_made_readable_without_the_model() -> None:
    page = """<!doctype html><html><head><title>Watch</title><style>
    body { background: #101014; color: #eee; padding: 2rem } button { padding: 1rem; border: 0 }
    .go { background: #ffe600; color: #fff } .stop { background: #222; color: #333 } .stop:hover { color: #fff }
    </style></head><body><h1>Stopwatch</h1><button class="go">Start</button><button class="stop">Stop</button>
    <p>Fine as it is</p><p style="color:#1a1a20">Lost in the dark</p></body></html>"""
    found = tryout.problems(page)
    assert [f for f in found if "hardly readable" in f]
    clear = tryout.mended(page, found)
    assert tryout.problems(clear) == []
    added = clear.split("/* Text that was too faint to read */")[1].split("</style>")[0].strip().splitlines()
    assert len(added) == 3 and added[0].startswith("button.go {") and "button.stop:not(:hover)" in added[1]
    assert "p:nth-child(" in added[2]
    assert tryout.mended(clear, []) == clear


@pytest.mark.skipif(pdf.browser() is None, reason="no browser on this PC")
def test_a_page_that_is_too_wide_is_made_to_fit_without_the_model() -> None:
    page = """<!doctype html><html><head><title>Watch</title><style>
    body { margin: 0; padding: 2rem; font-family: sans-serif } h1 { font-size: 120px; white-space: nowrap }
    .laps { display: grid; grid-template-columns: repeat(4, 240px); gap: 1rem } .row { display: flex; gap: 1rem }
    .row button { min-width: 180px } canvas { width: 900px }
    </style></head><body><h1>Stopwatch for all</h1><div class="row"><button>Start</button><button>Stop</button>
    <button>Lap</button></div><div class="laps"><p>One</p><p>Two</p><p>Three</p><p>Four</p></div>
    <canvas width="900" height="200"></canvas></body></html>"""
    found = tryout.problems(page)
    assert len([f for f in found if "too wide" in f]) == 2
    fits = tryout.mended(page, found)
    assert tryout.problems(fits) == []
    assert "@media (max-width: 700px)" in fits and fits.count("<style") == 1


@pytest.mark.parametrize(
    ("said", "size"),
    [
        ("make a PowerPoint with 5 slides about tea", "brief"),
        ("make a PowerPoint with five slides about tea", "brief"),
        ("make a PowerPoint with ten slides about tea", "deep"),
        ("write a three-page Word document about tea", "medium"),
        ("make slides about tea, two slides per country", "deep"),
        ("write a report about the three pages of the constitution", "deep"),
    ],
)
def test_a_count_in_words_says_as_much_as_one_in_digits(said: str, size: str) -> None:
    wanted = order(said)
    assert wanted is not None and wanted.size == size
