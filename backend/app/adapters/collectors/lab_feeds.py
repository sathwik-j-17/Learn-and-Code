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
    # Added Dec 2026 for search coverage (each feed answered HTTP 200 when checked on 14 Dec 2026).
    # Mixed-topic feeds keep AI-relevant posts only.
    "nvidia_blog": (
        "NVIDIA Technical Blog",
        SourceType.NVIDIA_BLOG,
        "https://developer.nvidia.com/blog/feed/",
        True,
    ),
    "microsoft_research_blog": (
        "Microsoft Research",
        SourceType.MICROSOFT_RESEARCH_BLOG,
        "https://www.microsoft.com/en-us/research/feed/",
        True,
    ),
    "aws_ml_blog": (
        "AWS Machine Learning Blog",
        SourceType.AWS_ML_BLOG,
        "https://aws.amazon.com/blogs/machine-learning/feed/",
        False,
    ),
    "bair_blog": (
        "Berkeley AI Research",
        SourceType.BAIR_BLOG,
        "https://bair.berkeley.edu/blog/feed.xml",
        False,
    ),
    "simon_willison_blog": (
        "Simon Willison's Weblog",
        SourceType.SIMON_WILLISON_BLOG,
        "https://simonwillison.net/atom/everything/",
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
