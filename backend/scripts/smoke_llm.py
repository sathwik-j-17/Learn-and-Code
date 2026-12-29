"""Explicit, billable Langfuse generation smoke check."""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.adapters.llm import build_llm_client  # noqa: E402
from app.core.settings import Settings  # noqa: E402
from app.domain.entities import ChatMessage  # noqa: E402
from tests.collectors import GitHubTrendingStubCollector  # noqa: E402


async def main() -> None:
    client = build_llm_client(Settings())
    item = (await GitHubTrendingStubCollector().collect())[0]
    print((await client.explain(item)).model)
    reply = await client.chat("Answer briefly.", [ChatMessage(role="user", content="What is RAG?")])
    print(reply.model, reply.content[:100])


if __name__ == "__main__":
    asyncio.run(main())
