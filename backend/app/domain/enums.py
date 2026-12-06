from enum import Enum


class SourceType(str, Enum):
    GITHUB_TRENDING = "github_trending"
    OPENAI_BLOG = "openai_blog"
    ANTHROPIC_NEWS = "anthropic_news"
    HACKER_NEWS = "hacker_news"


class ProcessingStatus(str, Enum):
    COLLECTED = "collected"
    EXPLAINED = "explained"
    FAILED = "failed"
    SKIPPED_DUPLICATE = "skipped_duplicate"


class Category(str, Enum):
    AGENTS = "Agents"
    RAG = "RAG"
    MODELS = "Models"
    RESEARCH = "Research"
    DEVELOPER_TOOLS = "Developer Tools"
    INFRASTRUCTURE = "Infrastructure"
    PRODUCT = "Product"
    OTHER = "Other"
