from collections.abc import Sequence
from datetime import datetime, timezone

from app.domain.entities import RankedDiscovery
from app.domain.enums import SourceType

SOURCE_TIER_WEIGHTS: dict[str, float] = {
    SourceType.OPENAI_BLOG.value: 1.0,
    SourceType.ANTHROPIC_NEWS.value: 1.0,
    SourceType.HACKER_NEWS.value: 0.7,
    SourceType.GITHUB_TRENDING.value: 0.65,
}

HALF_LIFE_HOURS = 24.0


class CompositeRanker:
    """Transparent score: freshness + source tier + relevance."""

    def score(self, discovery: RankedDiscovery) -> float:
        freshness = self._freshness(discovery.published_at or discovery.generated_at)
        tier = SOURCE_TIER_WEIGHTS.get(discovery.source_type, 0.5)
        relevance = max(0.0, min(1.0, discovery.relevance_score))
        return round(0.40 * freshness + 0.30 * tier + 0.30 * relevance, 4)

    def rank(self, discoveries: Sequence[RankedDiscovery]) -> list[RankedDiscovery]:
        scored: list[RankedDiscovery] = []
        for item in discoveries:
            item.rank_score = self.score(item)
            scored.append(item)
        return sorted(scored, key=lambda d: d.rank_score, reverse=True)

    @staticmethod
    def _freshness(when: datetime) -> float:
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        age_hours = max(0.0, (datetime.now(timezone.utc) - when).total_seconds() / 3600.0)
        # Exponential decay with 24h half-life
        return 0.5 ** (age_hours / HALF_LIFE_HOURS)
