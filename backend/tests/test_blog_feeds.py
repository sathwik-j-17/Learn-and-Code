import pytest

from app.adapters.collectors import LIVE_SOURCES
from app.adapters.collectors.lab_feeds import LAB_FEEDS, build_lab_feed_collector
from app.domain.enums import ItemKind, SourceType, kind_for

ATOM = """<?xml version="1.0"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>Blog</title>
<entry><title>Faster LLM inference with speculative decoding</title>
<link rel="alternate" href="https://example.com/a"/><id>a</id>
<published>2026-12-10T10:00:00Z</published>
<summary>We speed up large language model inference on GPUs.</summary></entry>
<entry><title>A new telescope mirror</title>
<link rel="alternate" href="https://example.com/b"/><id>b</id>
<published>2026-12-09T10:00:00Z</published>
<summary>Astronomy news with no software at all.</summary></entry></feed>"""


class _Http:
    def __init__(self, body: str) -> None:
        self.body = body
        self.urls: list[str] = []

    async def get_text(self, url, params=None):  # noqa: ANN001, ANN201
        self.urls.append(url)
        return self.body

    async def get_json(self, url, params=None):  # noqa: ANN001, ANN201
        raise AssertionError("not used")


NEW_FEEDS = {
    "nvidia_blog": SourceType.NVIDIA_BLOG,
    "microsoft_research_blog": SourceType.MICROSOFT_RESEARCH_BLOG,
    "aws_ml_blog": SourceType.AWS_ML_BLOG,
    "bair_blog": SourceType.BAIR_BLOG,
    "simon_willison_blog": SourceType.SIMON_WILLISON_BLOG,
}


def test_the_five_new_blog_feeds_are_registered_and_collected():
    for name, source_type in NEW_FEEDS.items():
        assert name in LIVE_SOURCES and LAB_FEEDS[name][1] == source_type
        assert LAB_FEEDS[name][2].startswith("https://")
        assert kind_for(source_type) == ItemKind.NEWS


@pytest.mark.asyncio
async def test_a_mixed_topic_feed_keeps_only_ai_posts():
    collector = build_lab_feed_collector("nvidia_blog", _Http(ATOM))
    items = await collector.collect()
    assert [i.title for i in items] == ["Faster LLM inference with speculative decoding"]
    assert items[0].source_type == SourceType.NVIDIA_BLOG
    assert items[0].source_name == "NVIDIA Technical Blog"


@pytest.mark.asyncio
async def test_an_ml_only_feed_is_not_gated():
    http = _Http(ATOM)
    items = await build_lab_feed_collector("aws_ml_blog", http).collect()
    assert len(items) == 2 and http.urls == [LAB_FEEDS["aws_ml_blog"][2]]
