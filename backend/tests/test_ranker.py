from datetime import datetime, timedelta, timezone

from app.adapters.ranking import CompositeRanker
from app.domain.entities import RankedDiscovery
from app.domain.enums import SourceType


def _discovery(
    *,
    source_type: str,
    relevance: float,
    hours_ago: float,
    title: str = "t",
) -> RankedDiscovery:
    when = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
    return RankedDiscovery(
        id="1",
        raw_item_id="r1",
        title=title,
        summary_30s="s",
        problem="p",
        how_it_works="h",
        why_it_matters="w",
        who_should_care="who",
        category="Agents",
        deep_dive="d",
        uncertainty_notes="",
        relevance_score=relevance,
        rank_score=0.0,
        source_name="src",
        source_type=source_type,
        source_url="https://example.com",
        source_links=["https://example.com"],
        model="mock",
        prompt_version="v1",
        generated_at=when,
        published_at=when,
    )


def test_fresher_and_higher_tier_ranks_higher():
    ranker = CompositeRanker()
    lab = _discovery(
        source_type=SourceType.OPENAI_BLOG.value, relevance=0.9, hours_ago=1, title="lab"
    )
    old_hn = _discovery(
        source_type=SourceType.HACKER_NEWS.value, relevance=0.9, hours_ago=48, title="hn"
    )
    ranked = ranker.rank([old_hn, lab])
    assert ranked[0].title == "lab"
    assert ranked[0].rank_score > ranked[1].rank_score


def test_score_clamps_relevance():
    ranker = CompositeRanker()
    item = _discovery(source_type=SourceType.GITHUB_TRENDING.value, relevance=2.0, hours_ago=0)
    score = ranker.score(item)
    assert 0.0 <= score <= 1.0
