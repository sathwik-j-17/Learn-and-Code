from enum import Enum


class SourceType(str, Enum):
    # Stub / legacy sources (kept for offline dev and tests)
    GITHUB_TRENDING = "github_trending"
    OPENAI_BLOG = "openai_blog"
    ANTHROPIC_NEWS = "anthropic_news"
    HACKER_NEWS = "hacker_news"
    # Live sources
    HF_DAILY_PAPERS = "hf_daily_papers"
    HF_BLOG = "hf_blog"
    HF_MODELS = "hf_models"
    HF_DATASETS = "hf_datasets"
    HF_SPACES = "hf_spaces"
    ARXIV = "arxiv"
    GITHUB_SEARCH = "github_search"
    DEEPMIND_BLOG = "deepmind_blog"
    GOOGLE_RESEARCH_BLOG = "google_research_blog"
    META_ENGINEERING = "meta_engineering"
    NVIDIA_BLOG = "nvidia_blog"
    MICROSOFT_RESEARCH_BLOG = "microsoft_research_blog"
    AWS_ML_BLOG = "aws_ml_blog"
    BAIR_BLOG = "bair_blog"
    SIMON_WILLISON_BLOG = "simon_willison_blog"
    # Results of the optional Tavily web search (never collected on a schedule).
    WEB_SEARCH = "web_search"


class FeedSection(str, Enum):
    """Where an item shows up in the UI.

    ``news`` is the main discovery feed (posts, papers, repos, discussions).
    ``hub`` is the "Hub radar": trending Hugging Face models, datasets and Spaces,
    which are noisy and kept out of the main feed.
    """

    NEWS = "news"
    HUB = "hub"


HUB_SOURCE_TYPES = frozenset(
    {SourceType.HF_MODELS, SourceType.HF_DATASETS, SourceType.HF_SPACES}
)


class ItemKind(str, Enum):
    """What an item is, for the type filter chips and the card's type label."""

    PAPER = "paper"
    MODEL = "model"
    REPO = "repo"
    NEWS = "news"
    DISCUSSION = "discussion"


_KIND_BY_SOURCE: dict[SourceType, ItemKind] = {
    SourceType.HF_DAILY_PAPERS: ItemKind.PAPER,
    SourceType.ARXIV: ItemKind.PAPER,
    SourceType.HF_MODELS: ItemKind.MODEL,
    SourceType.HF_DATASETS: ItemKind.MODEL,
    SourceType.HF_SPACES: ItemKind.MODEL,
    SourceType.GITHUB_SEARCH: ItemKind.REPO,
    SourceType.GITHUB_TRENDING: ItemKind.REPO,
    SourceType.HACKER_NEWS: ItemKind.DISCUSSION,
}


def kind_for(source_type: SourceType) -> ItemKind:
    """Anything not listed (company and lab blogs) is news."""
    return _KIND_BY_SOURCE.get(source_type, ItemKind.NEWS)


def section_for(source_type: SourceType) -> FeedSection:
    return FeedSection.HUB if source_type in HUB_SOURCE_TYPES else FeedSection.NEWS


class ProcessingStatus(str, Enum):
    """Lifecycle of a raw item.

    Ingest only ever writes ``collected``. ``explained`` / ``failed`` describe the
    on-demand summary generated when a reader first opens the item.
    """

    COLLECTED = "collected"
    EXPLAINED = "explained"
    FAILED = "failed"
    SKIPPED_DUPLICATE = "skipped_duplicate"


class SummaryStatus(str, Enum):
    NONE = "none"
    READY = "ready"
    FAILED = "failed"

    @classmethod
    def from_processing(cls, status: ProcessingStatus) -> "SummaryStatus":
        if status == ProcessingStatus.EXPLAINED:
            return cls.READY
        if status == ProcessingStatus.FAILED:
            return cls.FAILED
        return cls.NONE


class Category(str, Enum):
    AGENTS = "Agents"
    RAG = "RAG"
    MODELS = "Models"
    RESEARCH = "Research"
    DEVELOPER_TOOLS = "Developer Tools"
    INFRASTRUCTURE = "Infrastructure"
    PRODUCT = "Product"
    OTHER = "Other"
