"""One-off live check against Groq using root .env settings."""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.adapters.collectors.github import GitHubTrendingStubCollector
from app.adapters.llm.openai_compatible import OpenAICompatibleLlmClient
from app.core.settings import Settings


async def main() -> None:
    settings = Settings()
    if settings.use_mock_llm or not settings.llm_api_key:
        raise SystemExit("Set USE_MOCK_LLM=false and LLM_API_KEY in .env first")

    client = OpenAICompatibleLlmClient(settings)
    item = (await GitHubTrendingStubCollector().collect())[0]
    result = await client.explain(item)
    print("title=", result.title)
    print("category=", result.category)
    print("summary=", result.summary_30s[:200])
    print("model=", result.model)


if __name__ == "__main__":
    asyncio.run(main())
