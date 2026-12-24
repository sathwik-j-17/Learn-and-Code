"""Shared HTTP plumbing for live collectors: timeouts, UA, auth per host, pacing."""

import asyncio
import time
from typing import Any, Protocol
from urllib.parse import urlparse

import httpx

DEFAULT_USER_AGENT = (
    "AI-Knowledge-Radar/0.2 (+https://github.com/sathwikjillelamudi/ai-newsletter)"
)


class HttpFetcher(Protocol):
    async def get_json(
        self, url: str, params: dict[str, Any] | None = None
    ) -> Any:  # noqa: ANN401 - JSON
        ...

    async def get_text(self, url: str, params: dict[str, Any] | None = None) -> str:
        ...


class HttpxFetcher:
    """Small httpx wrapper used by every live collector.

    - one timeout for connect/read (``HTTP_TIMEOUT_SECONDS``)
    - a descriptive User-Agent
    - optional bearer tokens attached only to the matching host
      (``HF_TOKEN`` → huggingface.co, ``GITHUB_TOKEN`` → api.github.com)
    - an injectable transport for tests (``httpx.MockTransport``)
    """

    def __init__(
        self,
        timeout_seconds: float = 15.0,
        user_agent: str = DEFAULT_USER_AGENT,
        host_tokens: dict[str, str] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        max_bytes: int = 5_000_000,
    ) -> None:
        self._timeout = httpx.Timeout(timeout_seconds)
        self._user_agent = user_agent
        self._host_tokens = {h: t for h, t in (host_tokens or {}).items() if t}
        self._transport = transport
        self._max_bytes = max_bytes

    def _headers(self, url: str, accept: str) -> dict[str, str]:
        headers = {"User-Agent": self._user_agent, "Accept": accept}
        host = (urlparse(url).hostname or "").lower()
        token = self._host_tokens.get(host)
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    async def _get(self, url: str, params: dict[str, Any] | None, accept: str) -> httpx.Response:
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(
                    timeout=self._timeout,
                    follow_redirects=True,
                    transport=self._transport,
                ) as client:
                    response = await client.get(
                        url, params=params, headers=self._headers(url, accept)
                    )
                    if response.status_code in {429, 502, 503} and attempt < 2:
                        await asyncio.sleep(0.4 * (attempt + 1))
                        continue
                    response.raise_for_status()
                    if len(response.content) > self._max_bytes:
                        raise ValueError(f"Response from {url} exceeded {self._max_bytes} bytes")
                    return response
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_error = exc
                if attempt >= 2:
                    raise
                await asyncio.sleep(0.4 * (attempt + 1))
        if last_error:
            raise last_error
        raise RuntimeError(f"GET {url} failed after retries")

    async def get_json(self, url: str, params: dict[str, Any] | None = None) -> Any:  # noqa: ANN401
        return (await self._get(url, params, "application/json")).json()

    async def get_text(self, url: str, params: dict[str, Any] | None = None) -> str:
        accept = "application/rss+xml, application/atom+xml, application/xml, text/xml, text/html"
        return (await self._get(url, params, accept)).text

    async def get_text_public(
        self, url: str, is_public, max_hops: int = 5
    ) -> str:  # noqa: ANN001
        """GET ``url`` without auto-redirects; each hop must pass ``is_public``."""
        accept = "application/rss+xml, application/atom+xml, application/xml, text/xml, text/html"
        current = url
        async with httpx.AsyncClient(
            timeout=self._timeout,
            follow_redirects=False,
            transport=self._transport,
        ) as client:
            for _ in range(max_hops + 1):
                if not await is_public(current):
                    raise ValueError(f"refusing non-public URL {current}")
                response = await client.get(current, headers=self._headers(current, accept))
                if response.is_redirect:
                    location = response.headers.get("location")
                    if not location:
                        raise ValueError("redirect without Location")
                    current = str(response.url.join(location))
                    continue
                response.raise_for_status()
                if len(response.content) > self._max_bytes:
                    raise ValueError(f"Response from {current} exceeded {self._max_bytes} bytes")
                return response.text
        raise ValueError(f"too many redirects fetching {url}")


class RateGate:
    """Enforces a minimum interval between requests (e.g. arXiv: 1 request / 3 s)."""

    def __init__(self, min_interval_seconds: float) -> None:
        self._min_interval = min_interval_seconds
        self._lock = asyncio.Lock()
        self._last = 0.0

    async def wait(self) -> None:
        async with self._lock:
            now = time.monotonic()
            delay = self._last + self._min_interval - now
            if delay > 0:
                await asyncio.sleep(delay)
            self._last = time.monotonic()
