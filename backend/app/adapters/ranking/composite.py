import math
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone

from app.domain.entities import RawItemRecord
from app.domain.enums import SourceType
from app.domain.ports import Ranker
from app.domain.text import ai_relevance

SOURCE_TIER_WEIGHTS: dict[str, float] = {
    # First-party lab posts
    SourceType.OPENAI_BLOG.value: 1.0,
    SourceType.ANTHROPIC_NEWS.value: 1.0,
    SourceType.DEEPMIND_BLOG.value: 0.95,
    SourceType.GOOGLE_RESEARCH_BLOG.value: 0.85,
    SourceType.META_ENGINEERING.value: 0.8,
    SourceType.MICROSOFT_RESEARCH_BLOG.value: 0.8,
    SourceType.BAIR_BLOG.value: 0.75,
    SourceType.SIMON_WILLISON_BLOG.value: 0.75,
    SourceType.NVIDIA_BLOG.value: 0.7,
    SourceType.AWS_ML_BLOG.value: 0.6,
    SourceType.WEB_SEARCH.value: 0.4,
    SourceType.HF_BLOG.value: 0.85,
    # Papers
    SourceType.HF_DAILY_PAPERS.value: 0.9,
    SourceType.ARXIV.value: 0.6,
    # Community / repos
    SourceType.HACKER_NEWS.value: 0.7,
    SourceType.GITHUB_TRENDING.value: 0.65,
    SourceType.GITHUB_SEARCH.value: 0.65,
    # Hub radar
    SourceType.HF_MODELS.value: 0.8,
    SourceType.HF_DATASETS.value: 0.6,
    SourceType.HF_SPACES.value: 0.65,
}

# Sources that are AI-focused by construction (no keyword gate needed).
AI_NATIVE_SOURCES = frozenset(
    {
        SourceType.OPENAI_BLOG.value,
        SourceType.ANTHROPIC_NEWS.value,
        SourceType.DEEPMIND_BLOG.value,
        SourceType.HF_BLOG.value,
        SourceType.BAIR_BLOG.value,
        SourceType.AWS_ML_BLOG.value,
        SourceType.HF_DAILY_PAPERS.value,
        SourceType.ARXIV.value,
        SourceType.HF_MODELS.value,
        SourceType.HF_DATASETS.value,
        SourceType.HF_SPACES.value,
    }
)

# Popularity metric → value that counts as "very popular" (score 1.0, log scale).
ENGAGEMENT_REFERENCE: dict[str, float] = {
    "points": 500.0,  # HN
    "comments": 300.0,  # HN / HF papers
    "upvotes": 100.0,  # HF daily papers
    "trending_score": 2000.0,  # HF hub
    "likes": 5000.0,  # HF hub (cumulative, so only a fallback)
    "stars": 5000.0,  # GitHub
}

# Which metrics count for a source. Hub repos rank on trendingScore (what is hot
# now), not on all-time likes/downloads.
PRIMARY_METRICS: dict[str, tuple[str, ...]] = {
    SourceType.HF_MODELS.value: ("trending_score",),
    SourceType.HF_DATASETS.value: ("trending_score",),
    SourceType.HF_SPACES.value: ("trending_score",),
    SourceType.HACKER_NEWS.value: ("points", "comments"),
    SourceType.GITHUB_SEARCH.value: ("stars",),
    SourceType.HF_DAILY_PAPERS.value: ("upvotes", "comments"),
}

HALF_LIFE_HOURS = 24.0

WEIGHTS = {"freshness": 0.40, "tier": 0.25, "engagement": 0.20, "relevance": 0.15}


class CompositeRanker:
    """Transparent, LLM-free score: freshness + source tier + engagement + AI relevance.

    Items without a publish date (e.g. trending Hub repos) fall back to when we
    collected them, so "trending now" stays fresh.
    """

    def score(self, item: RawItemRecord) -> float:
        when = item.published_at or item.collected_at
        source = item.source_type.value
        parts = {
            "freshness": self._freshness(when),
            "tier": SOURCE_TIER_WEIGHTS.get(source, 0.5),
            "engagement": self.engagement(item.metrics, PRIMARY_METRICS.get(source)),
            "relevance": self.relevance(item),
        }
        total = sum(WEIGHTS[k] * v for k, v in parts.items())
        return round(max(0.0, min(1.0, total)), 4)

    def rank(self, items: Sequence[RawItemRecord]) -> list[tuple[RawItemRecord, float]]:
        scored = [(item, self.score(item)) for item in items]
        return sorted(scored, key=lambda pair: pair[1], reverse=True)

    @staticmethod
    def engagement(metrics: dict[str, float], keys: tuple[str, ...] | None = None) -> float:
        best = 0.0
        for key in keys or tuple(ENGAGEMENT_REFERENCE):
            reference = ENGAGEMENT_REFERENCE[key]
            value = float(metrics.get(key, 0.0) or 0.0)
            if value <= 0:
                continue
            best = max(best, min(1.0, math.log1p(value) / math.log1p(reference)))
        return round(best, 4)

    @staticmethod
    def relevance(item: RawItemRecord) -> float:
        if item.source_type.value in AI_NATIVE_SOURCES:
            return 1.0
        return ai_relevance(item.title, item.extracted_content[:1000], " ".join(item.tags))

    @staticmethod
    def _freshness(when: datetime) -> float:
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        age_hours = max(0.0, (datetime.now(timezone.utc) - when).total_seconds() / 3600.0)
        # Exponential decay with 24h half-life
        return 0.5 ** (age_hours / HALF_LIFE_HOURS)


# One reader's private thumbs nudge their own feed:
#   final = clamp(base * (1 + feedback_boost), 0, 1)
# Big enough to break a near-tie, small enough that an old thumbs-up cannot bury a much
# fresher high-tier item.
FEEDBACK_BOOST = {1: 0.08, -1: -0.12}


def personal_score(base: float, feedback: int = 0) -> float:
    boost = FEEDBACK_BOOST.get(feedback, 0.0)
    return round(max(0.0, min(1.0, base * (1 + boost))), 4)


class PersonalRanker:
    """Wraps a ranker with one reader's votes. Only reorders the items it is given."""

    def __init__(self, base: Ranker, feedback: Mapping[str, int]) -> None:
        self._base = base
        self._feedback = feedback

    def score(self, item: RawItemRecord) -> float:
        return personal_score(self._base.score(item), self._feedback.get(item.id, 0))

    def rank(self, items: Sequence[RawItemRecord]) -> list[tuple[RawItemRecord, float]]:
        scored = [(item, self.score(item)) for item in items]
        return sorted(scored, key=lambda pair: pair[1], reverse=True)
