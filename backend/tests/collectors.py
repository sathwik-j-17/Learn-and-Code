from collections.abc import Sequence
from datetime import datetime, timedelta, timezone

from app.domain.entities import CollectedItem
from app.domain.enums import SourceType
from app.domain.hashing import content_hash


def stub_item(
    *,
    source_name: str,
    source_type: SourceType,
    title: str,
    url: str,
    extracted_content: str,
    hours_ago: int = 6,
    external_id: str = "",
) -> CollectedItem:
    published = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
    digest = content_hash(url, title, extracted_content)
    return CollectedItem(
        source_name=source_name,
        source_type=source_type,
        title=title,
        url=url,
        extracted_content=extracted_content,
        published_at=published,
        content_hash=digest,
        external_id=external_id or url,
    )


class GitHubTrendingStubCollector:
    name = "github_trending"

    async def collect(self) -> Sequence[CollectedItem]:
        return [
            stub_item(
                source_name="GitHub Trending",
                source_type=SourceType.GITHUB_TRENDING,
                title="acme/agent-harness",
                url="https://github.com/acme/agent-harness",
                extracted_content=(
                    "Agent Harness is an open-source toolkit for treating agent prompts, tools, "
                    "context windows, workflows, and evaluations as versioned software "
                    "components. It provides tracing hooks, replayable runs, and a simple "
                    "eval harness so teams can regression-test agent behavior instead of "
                    "relying on ad-hoc prompt edits."
                ),
                hours_ago=4,
                external_id="acme/agent-harness",
            )
        ]


class AnthropicStubCollector:
    name = "anthropic_news"

    async def collect(self) -> Sequence[CollectedItem]:
        return [
            stub_item(
                source_name="Anthropic News",
                source_type=SourceType.ANTHROPIC_NEWS,
                title="Claude computer use improvements for long-running tasks",
                url="https://www.anthropic.com/news/computer-use-stub",
                extracted_content=(
                    "Anthropic announces improvements to Claude computer use for longer sessions. "
                    "The update focuses on better tool-error recovery, clearer action traces, and "
                    "guidance for sandboxing desktop automation. The post emphasizes reliability "
                    "for multi-step workflows such as browsing docs and filling forms."
                ),
                hours_ago=18,
            )
        ]


class OpenAIBlogStubCollector:
    name = "openai_blog"

    async def collect(self) -> Sequence[CollectedItem]:
        return [
            stub_item(
                source_name="OpenAI Blog",
                source_type=SourceType.OPENAI_BLOG,
                title="Introducing structured outputs for safer tool calling",
                url="https://openai.com/index/structured-outputs-stub",
                extracted_content=(
                    "OpenAI describes structured outputs that constrain model responses to a "
                    "developer-supplied JSON schema. The post explains how schema-constrained "
                    "decoding reduces malformed tool arguments and makes agent pipelines more "
                    "reliable in production. It covers API usage examples and migration notes "
                    "for existing function-calling apps."
                ),
                hours_ago=10,
            )
        ]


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


def build_stub_collectors() -> list:
    return [
        GitHubTrendingStubCollector(),
        OpenAIBlogStubCollector(),
        AnthropicStubCollector(),
        HackerNewsStubCollector(),
    ]
