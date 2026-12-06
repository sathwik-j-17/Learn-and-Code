from collections.abc import Sequence

from app.adapters.collectors.base import stub_item
from app.domain.entities import CollectedItem
from app.domain.enums import SourceType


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
