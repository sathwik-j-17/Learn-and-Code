"""Fetch the readable text of an article, lazily, the first time someone opens it."""

import asyncio
import ipaddress
import re
from urllib.parse import urlparse

from app.adapters.collectors.http import HttpFetcher
from app.domain.text import normalize_ws, strip_html

MAX_ARTICLE_CHARS = 60_000
_META_DESC = re.compile(
    r"<meta[^>]+(?:name|property)=[\"'](?:og:)?description[\"'][^>]*content=[\"']([^\"']+)",
    re.IGNORECASE,
)
_PARAGRAPH = re.compile(r"<(p|li|h2|h3|pre|blockquote)\b[^>]*>(.*?)</\1>", re.I | re.S)
_DROP_BLOCKS = re.compile(
    r"<(script|style|noscript|svg|nav|header|footer|aside|form)\b.*?</\1>", re.I | re.S
)


def extract_article_text(html_text: str) -> str:
    """Best-effort main-text extraction (no external deps).

    Collects paragraph-like elements (<p>, <li>, <h2>, <h3>, <pre>, <blockquote>)
    outside nav/header/footer/aside, keeping sentence-length lines so menus and
    button labels drop out. Falls back to the meta/og description.
    """
    cleaned = _DROP_BLOCKS.sub(" ", html_text)
    parts: list[str] = []
    for tag, inner in _PARAGRAPH.findall(cleaned):
        text = normalize_ws(strip_html(inner))
        if tag.lower() in {"h2", "h3"} and 3 <= len(text) <= 120:
            parts.append(f"\n{text}")
        elif len(text) >= 40:
            parts.append(text)
    text = "\n".join(parts).strip()
    if len(text) < 200:
        meta = _META_DESC.search(html_text)
        if meta:
            description = normalize_ws(meta.group(1))
            text = f"{description}\n{text}".strip() if text else description
    return text[:MAX_ARTICLE_CHARS]


async def is_public_http_url(url: str) -> bool:
    """Refuse non-HTTP(S) URLs and hosts that resolve to private/loopback addresses.

    Item URLs come from third-party feeds (e.g. any link posted to HN), so the server
    must not be usable to reach internal services.
    """
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    host = parsed.hostname
    if host == "localhost" or host.endswith(".local") or host.endswith(".internal"):
        return False
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_reserved
            or address.is_multicast
            or address.is_unspecified
        ):
            return False
    return True


class HttpArticleFetcher:
    def __init__(self, http: HttpFetcher, check_public: bool = True) -> None:
        self._http = http
        self._check_public = check_public

    async def fetch_text(self, url: str) -> str:
        if self._check_public and not await is_public_http_url(url):
            return ""
        if not url.startswith(("http://", "https://")):
            return ""
        getter = getattr(self._http, "get_text_public", None)
        try:
            if self._check_public and callable(getter):
                html = await getter(url, is_public_http_url)
            else:
                html = await self._http.get_text(url)
        except ValueError:
            return ""
        return extract_article_text(html)
