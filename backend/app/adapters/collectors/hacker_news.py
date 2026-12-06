from collections.abc import Sequence

from app.adapters.collectors.base import stub_item
from app.domain.entities import CollectedItem
from app.domain.enums import SourceType


class HackerNewsStubCollector:
    name = "hacker_news"

    async def collect(self) -> Sequence[CollectedItem]:
        return [
            stub_item(
                source_name="Hacker News",
                source_type=SourceType.HACKER_NEWS,
                title="Show HN: MCP server for local vector search over your notes",
                url="https://news.ycombinator.com/item?id=stub-mcp-notes",
                extracted_content=(
                    "A Show HN post presents an MCP server that indexes local Markdown notes into "
                    "a vector store and exposes search tools to LLM clients. Commenters discuss "
                    "privacy of local embeddings, chunking strategies, and comparisons with "
                    "existing RAG plugins. The author links a GitHub repo and a short demo."
                ),
                hours_ago=8,
                external_id="stub-mcp-notes",
            )
        ]
