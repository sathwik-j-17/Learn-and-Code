"""First-party lab and research blog RSS feeds (verified Dec 2026)."""

from app.adapters.collectors.http import HttpFetcher
from app.adapters.collectors.rss import RssCollector
from app.domain.enums import SourceType

# name → (source_name, source_type, feed_url, require_ai)
LAB_FEEDS: dict[str, tuple[str, SourceType, str, bool]] = {
    # /blog/rss.xml 307s; /news/rss.xml is the live feed.
    "openai_news": (
        "OpenAI News",
        SourceType.OPENAI_BLOG,
        "https://openai.com/news/rss.xml",
        False,
    ),
    "deepmind_blog": (
        "Google DeepMind",
        SourceType.DEEPMIND_BLOG,
        "https://deepmind.google/blog/rss.xml",
        False,
    ),
    # Mixed topics (climate, health, ...): keep AI-relevant posts only.
    "google_research_blog": (
        "Google Research",
        SourceType.GOOGLE_RESEARCH_BLOG,
        "https://research.google/blog/rss/",
        True,
    ),
    # Meta AI blog has no RSS; Meta Engineering does, but is mixed-topic.
    "meta_engineering": (
        "Engineering at Meta",
        SourceType.META_ENGINEERING,
        "https://engineering.fb.com/feed/",
        True,
    ),
}


def build_lab_feed_collector(name: str, http: HttpFetcher, limit: int = 15) -> RssCollector:
    source_name, source_type, url, require_ai = LAB_FEEDS[name]
    return RssCollector(
        name=name,
        source_name=source_name,
        source_type=source_type,
        feed_url=url,
        http=http,
        limit=limit,
        require_ai=require_ai,
    )
