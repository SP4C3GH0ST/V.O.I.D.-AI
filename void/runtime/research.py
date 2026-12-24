"""What V.O.I.D. does before the model answers: understand the request, then look the facts up.

Left to itself a small model answers from memory, which is old, and invents what it does not remember. So the
decision is a separate short step with a fixed form, and the searching and reading are done by V.O.I.D.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

MAX_ARTICLES = 10
MAX_SEARCHES = 3
READ_CHARS = 72_000
"""For everything looked up in one turn together."""

Length = Literal["short", "medium", "long"]


class Plan(BaseModel):
    request: str = Field(default="", max_length=600)
    articles: list[str] = Field(default_factory=list)
    searches: list[str] = Field(default_factory=list)
    news: list[str] = Field(default_factory=list)
    length: Length = "medium"

    @property
    def lookups(self) -> list[tuple[str, dict[str, str]]]:
        """Tool calls to make, in order."""
        return [
            *(("read_article", {"name": n}) for n in self.articles),
            *(("web_search", {"query": q}) for q in self.searches),
            *(("news_search", {"query": q}) for q in self.news),
        ]


def _texts(most: int) -> dict[str, Any]:
    return {"type": "array", "items": {"type": "string"}, "maxItems": most}


SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "request": {"type": "string"},
        "articles": _texts(MAX_ARTICLES),
        "searches": _texts(MAX_SEARCHES),
        "news": _texts(MAX_SEARCHES),
        "length": {"type": "string", "enum": ["short", "medium", "long"]},
    },
    "required": ["request", "articles", "searches", "news", "length"],
}

_ASK = """\
{text}

---
Do not answer yet. First fill in this form as JSON. Today is {today}.
request: what I want, in one sentence, and the form or length only if my own words ask for one.{heard}
articles, searches, news: what to look up so that the answer is correct and current. Leave all three empty for small
  talk, feelings, creative writing, maths, a task on this PC, or something already answered above. Anything about the
  real world needs at least one.
articles: exact names of encyclopedia articles, for films, books, games, people, places and established subjects. When
  the answer covers several works, name every one of them, in order, each film with its year, for example "Iron Man
  2008 film". At most {articles}: the works I name or whose series I name come first (all four Avengers films, when I
  say the Avengers films), then the others that matter most. Do not also search the web for these.
searches: web searches for what changes: versions, products, prices, software, schedules, results.
news: topics for news of the last days. For the news in general use "world" and "top stories".
length: short for a remark, a single fact or a choice (which, who, when, how many); long only when my own
  words ask for something long, full, proper or detailed, or for the story of several works; otherwise medium."""

_HEARD = """ I said this aloud, so a word may
  have been misheard. If a word makes no sense here, put back what I must have said, for example the title or name
  that sounds like it and fits the subject."""

LENGTHS: dict[Length, str] = {
    "short": "Answer in one to three sentences, the answer itself first.",
    "medium": "Answer completely, without padding: usually 100 to 300 words.",
    "long": "Give the long version: 900 to 1500 words, with the specific names, events and outcomes in order.",
}


def question(text: str, spoken: bool, today: datetime) -> str:
    return _ASK.format(
        text=text, today=f"{today:%A %d %B %Y}", heard=_HEARD if spoken else "", articles=MAX_ARTICLES
    )


def _tidy(items: list[str], most: int) -> list[str]:
    return [t for t in dict.fromkeys(" ".join(i.split())[:200] for i in items) if t][:most]


def read_plan(content: str) -> Plan | None:
    try:
        plan = Plan.model_validate_json(content)
    except ValidationError:
        return None
    return plan.model_copy(
        update={
            "articles": _tidy(plan.articles, MAX_ARTICLES),
            "searches": _tidy(plan.searches, MAX_SEARCHES),
            "news": _tidy(plan.news, MAX_SEARCHES),
        }
    )


def best_page(sources: list[dict[str, str]], taken: set[str]) -> str | None:
    """The first result not read yet."""
    return next((s["url"] for s in sources if s["url"] not in taken), None)


def brief(plan: Plan, researched: bool) -> str:
    """Added to the owner's message when the model finally answers."""
    parts = [f"What I am asking for: {plan.request}" if plan.request else "", LENGTHS[plan.length]]
    if researched:
        parts.append(
            "Answer from the material you looked up. Where it says nothing, leave it out or say so; never fill a gap "
            "from memory."
        )
    return "(" + " ".join(p for p in parts if p) + ")"
