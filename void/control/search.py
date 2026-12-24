"""Live web search without an API key. The query leaves this PC; nothing else does.

Results are untrusted data. Providers are tried in the order that answered reliably from the owner's PC
(measured 2026-12-24); a provider that fails or returns nothing falls through to the next.
"""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlsplit

from ddgs import DDGS
from ddgs.exceptions import DDGSException

log = logging.getLogger("void.search")

PROVIDERS = ("bing", "yahoo", "google")
MAX_QUERY_CHARS = 300
MAX_RESULTS = 6
MAX_NEWS = 8
MAX_SNIPPET_CHARS = 500
TIMEOUT_S = 10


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


def news_search(query: str) -> dict[str, Any]:
    """Individual articles with dates. A general search for "news" returns site front pages, not stories."""
    query = _query(query)
    try:
        hits = DDGS(timeout=TIMEOUT_S).news(query, max_results=MAX_NEWS * 2, timelimit="w")
    except DDGSException as e:
        raise SearchError("news search is not answering right now") from e
    articles = []
    for hit in hits:
        parts = urlsplit(str(hit.get("url") or ""))
        # A bare domain or section page is not an article, and a press release is an advert.
        if parts.scheme != "https" or not parts.hostname or len(parts.path.strip("/")) < 12:
            continue
        if "press-release" in parts.path.lower() or "prnewswire" in parts.hostname:
            continue
        articles.append(
            {
                "title": " ".join(str(hit.get("title") or "").split())[:300],
                "url": parts.geturl(),
                "snippet": " ".join(str(hit.get("body") or "").split())[:MAX_SNIPPET_CHARS],
                "source": str(hit.get("source") or parts.hostname)[:80],
                "date": str(hit.get("date") or "")[:10],
            }
        )
    articles = [a for a in articles if a["title"]][:MAX_NEWS]
    if not articles:
        raise SearchError("no news articles were found for that search")
    return {"query": query, "results": articles}


def web_search(query: str) -> dict[str, Any]:
    query = _query(query)
    failures: list[str] = []
    for provider in PROVIDERS:
        try:
            hits = DDGS(timeout=TIMEOUT_S).text(query, max_results=MAX_RESULTS, backend=provider)
        except DDGSException as e:
            failures.append(f"{provider}: {type(e).__name__}")
            continue
        if results := _clean(hits):
            return {"query": query, "provider": provider, "results": results}
        failures.append(f"{provider}: no usable results")
    log.warning("web search failed (%s)", "; ".join(failures))
    raise SearchError("web search is not answering right now")
