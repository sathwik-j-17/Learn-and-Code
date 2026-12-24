"""New, fast-rising AI repos via the GitHub Search API (preferred over scraping Trending)."""

import logging
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

from app.adapters.collectors.http import HttpFetcher
from app.adapters.collectors.rss import parse_datetime
from app.domain.entities import CollectedItem
from app.domain.enums import SourceType
from app.domain.hashing import content_hash
from app.domain.text import normalize_ws

logger = logging.getLogger(__name__)

GITHUB_SEARCH = "https://api.github.com/search/repositories"


class GitHubSearchCollector:
    """One search per topic (``topic:a OR topic:b`` is rejected by GitHub).

    Unauthenticated search allows 10 requests/minute; set ``GITHUB_TOKEN`` for more.
    """

    name = "github_search"

    def __init__(
        self,
        http: HttpFetcher,
        topics: Sequence[str] = ("llm", "ai-agents", "generative-ai"),
        lookback_days: int = 7,
        min_stars: int = 20,
        limit: int = 15,
    ) -> None:
        self._http = http
        self._topics = [t.strip() for t in topics if t.strip()]
        self._lookback_days = lookback_days
        self._min_stars = min_stars
        self._limit = limit
        self.partial_errors: list[str] = []

    async def collect(self) -> Sequence[CollectedItem]:
        since = (datetime.now(timezone.utc) - timedelta(days=self._lookback_days)).date()
        repos: dict[str, dict[str, Any]] = {}
        errors: list[str] = []
        for topic in self._topics:
            try:
                payload = await self._http.get_json(
                    GITHUB_SEARCH,
                    {
                        "q": f"topic:{topic} created:>{since.isoformat()} "
                        f"stars:>={self._min_stars}",
                        "sort": "stars",
                        "order": "desc",
                        "per_page": self._limit,
                    },
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("GitHub search for topic %r failed: %s", topic, exc)
                errors.append(f"{topic}: {exc}")
                continue
            for repo in payload.get("items", []):
                repos.setdefault(str(repo.get("full_name")), repo)
        if errors and len(errors) == len(self._topics):
            raise RuntimeError("All GitHub searches failed: " + "; ".join(errors))
        self.partial_errors = errors
        return self.parse({"items": list(repos.values())})

    def parse(self, payload: dict[str, Any]) -> list[CollectedItem]:
        items: list[CollectedItem] = []
        repos = sorted(
            payload.get("items", []), key=lambda r: r.get("stargazers_count") or 0, reverse=True
        )
        for repo in repos:
            full_name = str(repo.get("full_name") or "")
            url = str(repo.get("html_url") or "")
            if not full_name or not url:
                continue
            description = normalize_ws(repo.get("description") or "")
            topics = [str(t) for t in repo.get("topics") or []]
            language = repo.get("language")
            parts = [description or "No description provided."]
            if language:
                parts.append(f"Language: {language}.")
            if topics:
                parts.append(f"Topics: {', '.join(topics[:8])}.")
            content = " ".join(parts)
            items.append(
                CollectedItem(
                    source_name="GitHub",
                    source_type=SourceType.GITHUB_SEARCH,
                    title=full_name,
                    url=url,
                    extracted_content=content,
                    published_at=parse_datetime(repo.get("created_at")),
                    content_hash=content_hash(url, full_name, content),
                    external_id=full_name,
                    metrics={
                        "stars": float(repo.get("stargazers_count") or 0),
                        "forks": float(repo.get("forks_count") or 0),
                    },
                    tags=topics[:6],
                )
            )
            if len(items) >= self._limit:
                break
        return items
