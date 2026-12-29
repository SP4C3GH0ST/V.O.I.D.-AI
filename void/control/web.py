"""Read one public HTTPS page and return its text. Untrusted content: returned as data, never executed.

SSRF guard: every hop is re-validated  https only, no credentials in the URL, port 443 only, and the host
must resolve only to globally routed addresses. Loopback, private, link-local and shared-address space are
denied. A fetch through a separate Playwright profile is documented as future work; this reader needs no
browser profile because it renders nothing and stores nothing.
"""

from __future__ import annotations

import ipaddress
import socket
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import httpx

MAX_PAGE_BYTES = 512 * 1024
MAX_TEXT_CHARS = 8_000
MAX_REDIRECTS = 5
_USER_AGENT = "VOID/0.1 public-page-reader"


class WebToolError(ValueError):
    """The page could not be read safely."""


def validate_public_url(url: object) -> str:
    if not isinstance(url, str) or not url or len(url) > 2_000:
        raise WebToolError("url must be text of at most 2000 characters")
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise WebToolError("only https public pages can be read")
    if not parsed.hostname:
        raise WebToolError("url has no host")
    if parsed.username or parsed.password:
        raise WebToolError("urls with credentials are not allowed")
    if parsed.port not in (None, 443):
        raise WebToolError("only the standard https port is allowed")
    _require_global_host(parsed.hostname)
    return url.split("#", 1)[0]


def _require_global_host(host: str) -> None:
    public_addresses(host)


def public_addresses(host: str) -> tuple[str, ...]:
    """Resolve `host` and refuse it unless every address is public. The caller connects to one of these."""
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except OSError as e:
        raise WebToolError(f"host {host!r} does not resolve") from e
    addresses = tuple(dict.fromkeys(str(info[4][0]) for info in infos))
    if not addresses:
        raise WebToolError(f"host {host!r} does not resolve")
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if not ip.is_global:
            raise WebToolError(
                f"host {host!r} is not a public address ({address}); non-public pages are refused"
            )
    return addresses


class _PinnedTransport(httpx.HTTPTransport):
    """Connect to the address that was just checked, so a second DNS lookup cannot swap in a private one."""

    def __init__(self, pins: dict[str, str]) -> None:
        super().__init__()
        self._pins = pins

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        pinned = self._pins.get(host or "")
        if pinned:
            request.headers["Host"] = host or ""
            request.extensions = {**request.extensions, "sni_hostname": host}
            request.url = request.url.copy_with(host=pinned)
        return super().handle_request(request)


def pinned_client(*, timeout: float, headers: dict[str, str]) -> httpx.Client:
    """HTTPS client that resolves once, checks the addresses, and connects only to those addresses."""
    host = ""
    pins: dict[str, str] = {}

    def pin(request: httpx.Request) -> None:
        nonlocal host
        name = request.url.host
        if not name or name == host:
            return
        host = name
        pins[name] = public_addresses(name)[0]

    return httpx.Client(
        timeout=httpx.Timeout(timeout),
        follow_redirects=False,
        headers=headers,
        transport=_PinnedTransport(pins),
        event_hooks={"request": [pin]},
    )


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []
        self._skip_depth = 0
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style", "noscript"):
            self._skip_depth += 1
        elif tag == "title":
            self._in_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "noscript") and self._skip_depth > 0:
            self._skip_depth -= 1
        elif tag == "title":
            self._in_title = False
        elif tag in ("p", "div", "li", "tr", "h1", "h2", "h3", "h4", "br"):
            self.text_parts.append(" ")

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        if self._in_title:
            self.title_parts.append(data)
        else:
            self.text_parts.append(data)


def _collapse(parts: list[str]) -> str:
    return " ".join(" ".join(parts).split())


def read_public_page(url: str) -> dict[str, object]:
    current = validate_public_url(url)
    with pinned_client(timeout=10.0, headers={"User-Agent": _USER_AGENT}) as client:
        for _ in range(MAX_REDIRECTS + 1):
            with client.stream("GET", current) as response:
                if response.status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get("location")
                    if not location:
                        raise WebToolError("redirect without a location")
                    current = validate_public_url(urljoin(current, location))
                    continue
                if response.status_code != 200:
                    raise WebToolError(f"page returned HTTP {response.status_code}")
                content_type = response.headers.get("content-type", "")
                if "text/html" not in content_type and "text/plain" not in content_type:
                    raise WebToolError(f"only HTML or plain text pages can be read, got {content_type!r}")
                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) > MAX_PAGE_BYTES:
                        break
                truncated_bytes = len(body) > MAX_PAGE_BYTES
                raw = bytes(body[:MAX_PAGE_BYTES])
                break
        else:
            raise WebToolError("too many redirects")
    if "text/plain" in content_type:
        title = ""
        text = _collapse([raw.decode("utf-8", errors="replace")])
    else:
        parser = _TextExtractor()
        parser.feed(raw.decode("utf-8", errors="replace"))
        title = _collapse(parser.title_parts)
        text = _collapse(parser.text_parts)
    truncated = truncated_bytes or len(text) > MAX_TEXT_CHARS
    return {"title": title, "text": text[:MAX_TEXT_CHARS], "url": current, "truncated": truncated}
