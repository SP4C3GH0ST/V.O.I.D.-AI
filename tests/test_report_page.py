"""The saved report page: safe, readable, and complete."""

from datetime import datetime

from void.control.report_page import build, final_text

BODY = """## research

Rough notes that should not be repeated in the finished page, kept long enough to be real text.

## review

# Solar policy in 2026

Opening paragraph with a [named source](https://example.org/a_(b)) and **bold** text.

## What changed

- First point, see https://example.org/plain_url_here.
- Second <script>alert(1)</script> point

| Country | Target |
|---|---|
| Spain | 81% |

## What is disputed

1. One [bad](javascript:alert(1)) link
"""


def test_the_page_shows_the_reviewed_report_once() -> None:
    page = build("solar policy report", BODY, when=datetime(2026, 12, 29))
    assert page.startswith("<!DOCTYPE html>")
    assert page.count("Solar policy in 2026</h1>") == 1
    assert "Rough notes" not in page
    assert "29 December 2026" in page and "2 sources" in page
    assert "<td>Spain</td>" in page and "<strong>bold</strong>" in page
    assert 'href="#s1"' in page and 'id="s2"' in page


def test_text_from_the_web_cannot_run_or_link_elsewhere() -> None:
    page = build("x", BODY)
    assert "<script" not in page and "&lt;script&gt;" in page
    assert 'href="javascript' not in page
    assert 'href="https://example.org/a_(b)"' in page
    assert 'href="https://example.org/plain_url_here"' in page


def test_a_report_without_a_review_step_is_kept() -> None:
    assert final_text("## research\n\nOnly notes.") == "Only notes."
    assert "Only notes." in build("Plain", "Only notes.")
