from collections.abc import Sequence

from app.adapters.collectors.base import stub_item
from app.domain.entities import CollectedItem
from app.domain.enums import SourceType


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
