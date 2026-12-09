from datetime import datetime, timedelta, timezone

from app.adapters.ranking import CompositeRanker
from app.domain.entities import RawItemRecord
from app.domain.enums import ProcessingStatus, SourceType


def _raw(
    *,
    source_type: SourceType,
    hours_ago: float | None,
    title: str = "New LLM release",
    metrics: dict[str, float] | None = None,
) -> RawItemRecord:
    now = datetime.now(timezone.utc)
    return RawItemRecord(
        id=title,
        source_name="src",
        source_type=source_type,
        title=title,
        url="https://example.com",
        extracted_content="text",
        content_hash=title,
        processing_status=ProcessingStatus.COLLECTED,
        collected_at=now,
        published_at=None if hours_ago is None else now - timedelta(hours=hours_ago),
        metrics=metrics or {},
    )


def test_fresher_and_higher_tier_ranks_higher():
    ranker = CompositeRanker()
    lab = _raw(source_type=SourceType.OPENAI_BLOG, hours_ago=1, title="lab")
    old_hn = _raw(source_type=SourceType.HACKER_NEWS, hours_ago=48, title="hn llm")
    ranked = ranker.rank([old_hn, lab])
    assert ranked[0][0].title == "lab"
    assert ranked[0][1] > ranked[1][1]


def test_engagement_boosts_score():
    ranker = CompositeRanker()
    quiet = _raw(source_type=SourceType.HACKER_NEWS, hours_ago=2, metrics={"points": 2})
    hot = _raw(source_type=SourceType.HACKER_NEWS, hours_ago=2, metrics={"points": 400})
    assert ranker.score(hot) > ranker.score(quiet)
    assert CompositeRanker.engagement({"points": 10_000}) == 1.0
    assert CompositeRanker.engagement({}) == 0.0


def test_off_topic_community_item_ranks_lower():
    ranker = CompositeRanker()
    ai = _raw(source_type=SourceType.HACKER_NEWS, hours_ago=1, title="Fine-tuning an LLM")
    other = _raw(source_type=SourceType.HACKER_NEWS, hours_ago=1, title="My sourdough recipe")
    assert ranker.score(ai) > ranker.score(other)


def test_missing_publish_date_uses_collected_at():
    ranker = CompositeRanker()
    item = _raw(source_type=SourceType.HF_MODELS, hours_ago=None, metrics={"trending_score": 600})
    score = ranker.score(item)
    assert 0.0 <= score <= 1.0
    assert score > 0.8


def test_hub_ranks_on_trending_not_all_time_likes():
    ranker = CompositeRanker()
    hot = _raw(
        source_type=SourceType.HF_MODELS,
        hours_ago=None,
        title="hot",
        metrics={"trending_score": 900, "likes": 100},
    )
    old_famous = _raw(
        source_type=SourceType.HF_MODELS,
        hours_ago=None,
        title="famous",
        metrics={"trending_score": 50, "likes": 90_000},
    )
    assert ranker.score(hot) > ranker.score(old_famous)


def test_diversify_caps_per_source_and_backfills():
    from app.application.list_feed import diversify

    papers = [
        (_raw(source_type=SourceType.ARXIV, hours_ago=1, title=f"p{i}"), 0.9) for i in range(5)
    ]
    hn = [(_raw(source_type=SourceType.HACKER_NEWS, hours_ago=1, title="hn llm"), 0.5)]
    picked = diversify(papers + hn, limit=3, max_per_source=2)
    assert [p[0].title for p in picked] == ["p0", "p1", "hn llm"]
    backfilled = diversify(papers + hn, limit=5, max_per_source=2)
    assert len(backfilled) == 5
    assert backfilled[0][1] >= backfilled[-1][1]
