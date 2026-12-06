from app.adapters.collectors.anthropic import AnthropicStubCollector
from app.adapters.collectors.github import GitHubTrendingStubCollector
from app.adapters.collectors.hacker_news import HackerNewsStubCollector
from app.adapters.collectors.openai_blog import OpenAIBlogStubCollector

__all__ = [
    "AnthropicStubCollector",
    "GitHubTrendingStubCollector",
    "HackerNewsStubCollector",
    "OpenAIBlogStubCollector",
]


def build_stub_collectors() -> list:
    return [
        GitHubTrendingStubCollector(),
        OpenAIBlogStubCollector(),
        AnthropicStubCollector(),
        HackerNewsStubCollector(),
    ]
