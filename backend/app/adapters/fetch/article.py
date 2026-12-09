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
_BLOCKS = (
    re.compile(r"<article\b.*?</article>", re.IGNORECASE | re.DOTALL),
    re.compile(r"<main\b.*?</main>", re.IGNORECASE | re.DOTALL),
    re.compile(r"<body\b.*?</body>", re.IGNORECASE | re.DOTALL),
)


def extract_article_text(html_text: str) -> str:
    """Best-effort main-text extraction (no external deps).

    Prefers <article>, then <main>, then <body>; keeps sentence-like lines so menus
    and button labels drop out. Falls back to the meta description.
    """
    block = html_text
    for pattern in _BLOCKS:
        match = pattern.search(html_text)
        if match:
            block = match.group(0)
            break
    lines = [line for line in strip_html(block).split("\n") if len(line) >= 40]
    text = "\n".join(lines).strip()
    if not text:
        meta = _META_DESC.search(html_text)
        text = normalize_ws(meta.group(1)) if meta else ""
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
        return extract_article_text(await self._http.get_text(url))
