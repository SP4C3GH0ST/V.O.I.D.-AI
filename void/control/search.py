"""Live web search without an API key. The query leaves this PC; nothing else does.

Results are untrusted data. Providers are tried in the order that answered reliably from the owner's PC
(measured 2026-12-24); a provider that fails or returns nothing falls through to the next.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any
from urllib.parse import quote, urlsplit

import httpx
from ddgs import DDGS
from ddgs.exceptions import DDGSException

log = logging.getLogger("void.search")

# Yahoo is tried twice: it was the only one that answered from this PC, and it sometimes refuses once.
PROVIDERS = ("yahoo", "yahoo", "duckduckgo", "brave", "mojeek", "duckduckgo")
MAX_QUERY_CHARS = 300
MAX_RESULTS = 8
MAX_NEWS = 12
MAX_SNIPPET_CHARS = 500
TIMEOUT_S = 18
_TODAY = re.compile(r"\b(today|tonight|this morning|this afternoon|this evening)\b", re.I)


MAX_ARTICLE_CHARS = 9_000
_WIKIPEDIA = "https://en.wikipedia.org"
_AGENT = "VOID/0.1 (personal assistant; https://github.com/SP4C3GH0ST/V.O.I.D.-AI)"
_STORY = re.compile(
    r"^== ?(Plot|Plot summary|Synopsis|Story|Premise)[^=\n]*==\n(.*?)(?=^== ?[^=]|\Z)", re.M | re.S
)


class SearchError(RuntimeError):
    """No provider returned results. Reported to the owner, never replaced with invented results."""


def _clean(hits: list[dict[str, Any]]) -> list[dict[str, str]]:
    seen: set[str] = set()
    results: list[dict[str, str]] = []
    for hit in hits:
        url = str(hit.get("href") or "")
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname or url in seen:
            continue
        seen.add(url)
        results.append(
            {
                "title": " ".join(str(hit.get("title") or parts.hostname).split())[:200],
                "url": url,
                "snippet": " ".join(str(hit.get("body") or "").split())[:MAX_SNIPPET_CHARS],
            }
        )
    return results[:MAX_RESULTS]


def _query(query: str) -> str:
    query = " ".join(query.split())
    if not query or len(query) > MAX_QUERY_CHARS:
        raise SearchError(f"search text must be 1-{MAX_QUERY_CHARS} characters")
    return query


def news_search(query: str, *, limit: int | None = None) -> dict[str, Any]:
    """Individual articles with dates. A general search for "news" returns site front pages, not stories."""
    query = _query(query)
    want = max(1, min(int(limit or MAX_NEWS), 20))
    # "Today" → day window; otherwise the past week so there is enough material for a long list.
    window = "d" if _TODAY.search(query) else "w"
    try:
        hits = DDGS(timeout=TIMEOUT_S).news(query, max_results=max(want * 3, 24), timelimit=window)
    except DDGSException as e:
        raise SearchError("news search is not answering right now") from e
    articles = []
    seen: set[str] = set()
    for hit in hits:
        parts = urlsplit(str(hit.get("url") or ""))
        # A bare domain or section page is not an article, and a press release is an advert.
        if parts.scheme != "https" or not parts.hostname or len(parts.path.strip("/")) < 12:
            continue
        if "press-release" in parts.path.lower() or "prnewswire" in parts.hostname:
            continue
        url = parts.geturl()
        if url in seen:
            continue
        seen.add(url)
        articles.append(
            {
                "title": " ".join(str(hit.get("title") or "").split())[:300],
                "url": url,
                "snippet": " ".join(str(hit.get("body") or "").split())[:MAX_SNIPPET_CHARS],
                "source": str(hit.get("source") or parts.hostname)[:80],
                "date": str(hit.get("date") or "")[:10],
            }
        )
    articles = [a for a in articles if a["title"]][:want]
    if not articles:
        raise SearchError("no news articles were found for that search")
    return {"query": query, "results": articles}


def web_search(query: str) -> dict[str, Any]:
    query = _query(query)
    failures: list[str] = []
    # Two full passes: providers flap under load; one refuse used to abort the whole Deep turn.
    for round_i in range(2):
        for provider in PROVIDERS:
            try:
                hits = DDGS(timeout=TIMEOUT_S).text(query, max_results=MAX_RESULTS, backend=provider)
            except DDGSException as e:
                failures.append(f"{provider}: {type(e).__name__}")
                continue
            if results := _clean(hits):
                return {"query": query, "provider": provider, "results": results}
            failures.append(f"{provider}: no usable results")
        if round_i == 0:
            time.sleep(0.6)
    log.warning("web search failed (%s)", "; ".join(failures))
    raise SearchError("web search is not answering right now")


def _closest(name: str, titles: list[str]) -> str:
    """The title that is `name` itself, rather than a sequel, a soundtrack or a re-release."""

    def plain(text: str) -> str:
        words = re.findall(r"\w+", re.sub(r"\(.*?\)", " ", text).casefold().removeprefix("the "))
        return " ".join(w for w in words if w != "film" and not re.fullmatch(r"(19|20)\d\d", w))

    same = [t for t in titles if plain(t) == plain(name)]
    year = re.search(r"\b(19|20)\d\d\b", name)
    films = [t for t in same if name.casefold().endswith("film") and t.endswith("film)")]
    return next((t for t in same if year and year[0] in t), (films or same or titles)[0])


def article(name: str) -> dict[str, str]:
    """The Wikipedia article that best matches `name`, as plain text. For a film or book: its opening and plot."""
    name = _query(name)
    base: dict[str, str | int] = {"action": "query", "format": "json", "formatversion": 2}
    try:
        with httpx.Client(timeout=TIMEOUT_S, headers={"User-Agent": _AGENT}) as client:

            def ask(**params: str | int) -> Any:
                response = client.get(f"{_WIKIPEDIA}/w/api.php", params=base | params)
                response.raise_for_status()
                return response.json()["query"]

            hits = ask(list="search", srsearch=name, srlimit=5)["search"]
            best = _closest(name, [str(h["title"]) for h in hits])
            for wait in (0.0, 0.5, 1.5):  # under load it sometimes sends the page without its text
                time.sleep(wait)
                page = ask(prop="extracts", explaintext=1, redirects=1, titles=best)["pages"][0]
                if page.get("extract"):
                    break
            title, text = str(page["title"]), str(page["extract"])
    except (KeyError, IndexError):
        raise SearchError(f"no article was found for {name}") from None
    except (httpx.HTTPError, ValueError) as e:
        raise SearchError("Wikipedia is not answering right now") from e
    if story := _STORY.search(text):
        text = f"{text.split(chr(10) + '==', 1)[0][:1_200]}\n\n{story[1]}:\n{story[2]}"
    url = f"{_WIKIPEDIA}/wiki/{quote(title.replace(' ', '_'))}"
    return {"title": title, "url": url, "text": text.strip()[:MAX_ARTICLE_CHARS]}
