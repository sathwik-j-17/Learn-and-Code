"""Hugging Face collectors: Daily Papers, blog RSS, and trending models/datasets/Spaces."""

from collections.abc import Sequence
from typing import Any, Literal

from app.adapters.collectors.http import HttpFetcher
from app.adapters.collectors.rss import RssCollector, parse_datetime
from app.domain.entities import CollectedItem
from app.domain.enums import SourceType
from app.domain.hashing import content_hash
from app.domain.text import normalize_ws, strip_html

HF_API = "https://huggingface.co/api"
HF_BLOG_FEED = "https://huggingface.co/blog/feed.xml"


class HfDailyPapersCollector:
    """https://huggingface.co/api/daily_papers — curated papers with upvotes."""

    name = "hf_daily_papers"

    def __init__(self, http: HttpFetcher, limit: int = 15) -> None:
        self._http = http
        self._limit = limit

    async def collect(self) -> Sequence[CollectedItem]:
        payload = await self._http.get_json(f"{HF_API}/daily_papers", {"limit": self._limit})
        return self.parse(payload)

    def parse(self, payload: list[dict[str, Any]] | dict[str, Any]) -> list[CollectedItem]:
        if not isinstance(payload, list):
            raise ValueError("HF daily papers API returned a non-list payload")
        items: list[CollectedItem] = []
        for entry in payload:
            paper = entry.get("paper") or {}
            paper_id = str(paper.get("id") or "").strip()
            title = normalize_ws(paper.get("title") or entry.get("title") or "")
            if not paper_id or not title:
                continue
            abstract = normalize_ws(paper.get("summary") or entry.get("summary") or "")
            url = f"https://huggingface.co/papers/{paper_id}"
            extra = {
                "arxiv_id": paper_id,
                "pdf_url": f"https://arxiv.org/pdf/{paper_id}",
            }
            if paper.get("githubRepo"):
                extra["github_repo"] = str(paper["githubRepo"])
            if paper.get("projectPage"):
                extra["project_page"] = str(paper["projectPage"])
            if paper.get("ai_summary"):
                # Hugging Face's own one-line summary (free to us, not our LLM).
                extra["hf_ai_summary"] = normalize_ws(str(paper["ai_summary"]))
            authors = [a.get("name", "") for a in paper.get("authors") or [] if a.get("name")]
            if authors:
                extra["authors"] = ", ".join(authors[:6]) + (" et al." if len(authors) > 6 else "")
            items.append(
                CollectedItem(
                    source_name="Hugging Face Daily Papers",
                    source_type=SourceType.HF_DAILY_PAPERS,
                    title=title,
                    url=url,
                    extracted_content=abstract,
                    published_at=parse_datetime(
                        paper.get("submittedOnDailyAt")
                        or entry.get("publishedAt")
                        or paper.get("publishedAt")
                    ),
                    content_hash=content_hash(url, title, abstract),
                    external_id=paper_id,
                    metrics={
                        "upvotes": float(paper.get("upvotes") or 0),
                        "comments": float(entry.get("numComments") or 0),
                    },
                    tags=[str(k) for k in (paper.get("ai_keywords") or [])[:5]],
                    extra=extra,
                )
            )
            if len(items) >= self._limit:
                break
        return items


HubKind = Literal["models", "datasets", "spaces"]

_HUB_META: dict[str, tuple[SourceType, str, str]] = {
    "models": (SourceType.HF_MODELS, "Hugging Face trending models", ""),
    "datasets": (SourceType.HF_DATASETS, "Hugging Face trending datasets", "datasets/"),
    "spaces": (SourceType.HF_SPACES, "Hugging Face trending Spaces", "spaces/"),
}


class HfTrendingCollector:
    """Trending Hub repos via ``/api/{kind}?sort=trendingScore`` (``sort=trending`` is invalid).

    These feed the "Hub radar" section, not the main news feed. They have no publish
    date (trending is "now"), so the ranker uses the collection time.
    """

    def __init__(self, http: HttpFetcher, kind: HubKind, limit: int = 15) -> None:
        self._http = http
        self._kind = kind
        self._limit = limit
        self.name = f"hf_trending_{kind}"

    async def collect(self) -> Sequence[CollectedItem]:
        payload = await self._http.get_json(
            f"{HF_API}/{self._kind}", {"sort": "trendingScore", "limit": self._limit}
        )
        return self.parse(payload)

    def parse(self, payload: list[dict[str, Any]]) -> list[CollectedItem]:
        source_type, source_name, prefix = _HUB_META[self._kind]
        items: list[CollectedItem] = []
        for repo in payload or []:
            repo_id = str(repo.get("id") or repo.get("modelId") or "").strip()
            if not repo_id or repo.get("private") or repo.get("disabled"):
                continue
            url = f"https://huggingface.co/{prefix}{repo_id}"
            tags = [
                str(t)
                for t in repo.get("tags") or []
                if ":" not in str(t) and str(t) not in {"region", "endpoints_compatible"}
            ][:6]
            content = self._describe(repo, tags)
            extra: dict[str, str] = {}
            if repo.get("createdAt"):
                extra["created_at"] = str(repo["createdAt"])
            if repo.get("pipeline_tag"):
                extra["pipeline_tag"] = str(repo["pipeline_tag"])
            if repo.get("sdk"):
                extra["sdk"] = str(repo["sdk"])
            items.append(
                CollectedItem(
                    source_name=source_name,
                    source_type=source_type,
                    title=repo_id,
                    url=url,
                    extracted_content=content,
                    published_at=None,
                    content_hash=content_hash(url, repo_id, content),
                    external_id=repo_id,
                    metrics={
                        "trending_score": float(repo.get("trendingScore") or 0),
                        "likes": float(repo.get("likes") or 0),
                        "downloads": float(repo.get("downloads") or 0),
                    },
                    tags=tags,
                    extra=extra,
                )
            )
            if len(items) >= self._limit:
                break
        return items

    def _describe(self, repo: dict[str, Any], tags: list[str]) -> str:
        description = strip_html(str(repo.get("description") or ""))
        if description:
            return normalize_ws(description)[:1500]
        parts: list[str] = []
        if self._kind == "models":
            task = repo.get("pipeline_tag")
            library = repo.get("library_name")
            parts.append(f"Trending {task} model" if task else "Trending model")
            if library:
                parts.append(f"built with {library}")
        elif self._kind == "spaces":
            sdk = repo.get("sdk")
            parts.append(f"Trending {sdk} Space (demo app)" if sdk else "Trending Space (demo app)")
        else:
            parts.append("Trending dataset")
        text = " ".join(parts) + " on the Hugging Face Hub."
        if tags:
            text += f" Tags: {', '.join(tags)}."
        return text


def build_hf_blog_collector(http: HttpFetcher, limit: int = 15) -> RssCollector:
    """HF blog RSS has title/link/date only; the body is fetched lazily on first open."""
    return RssCollector(
        name="hf_blog",
        source_name="Hugging Face Blog",
        source_type=SourceType.HF_BLOG,
        feed_url=HF_BLOG_FEED,
        http=http,
        limit=limit,
    )
