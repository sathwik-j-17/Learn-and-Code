"""One-off live check of the summary + chat path against a real provider.

    uv run python scripts/smoke_llm.py --provider hf_router   # needs HF_TOKEN
    uv run python scripts/smoke_llm.py --provider groq        # needs GROQ_API_KEY

Reads keys from the root .env. Spends a fraction of a cent. Replaces smoke_groq.py.
"""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.adapters.collectors.stubs.github import GitHubTrendingStubCollector  # noqa: E402
from app.adapters.llm import UsageTracker, groq_client, hf_router_client  # noqa: E402
from app.application.chat import (  # noqa: E402
    build_chat_system_prompt,
    is_refusal,
    split_follow_ups,
)
from app.core.logging import configure_logging  # noqa: E402
from app.core.settings import Settings  # noqa: E402
from app.domain.entities import ChatMessage  # noqa: E402


async def main(provider: str) -> None:
    settings = Settings()
    configure_logging(settings)
    usage = UsageTracker()
    if provider == "hf_router":
        if not settings.hf_token:
            raise SystemExit("Set HF_TOKEN in .env first")
        client = hf_router_client(settings, usage)
    else:
        if not settings.groq_api_key:
            raise SystemExit("Set GROQ_API_KEY in .env first")
        client = groq_client(settings, usage)

    item = (await GitHubTrendingStubCollector().collect())[0]
    result = await client.explain(item)
    print("model    =", result.model)
    print("category =", result.category)
    print("summary  =", result.summary_30s[:200])

    system = build_chat_system_prompt(
        item.title, item.url, item.source_name, item.extracted_content
    )
    for question in ("What does it do?", "How does this compare to similar tools?"):
        reply = await client.chat(system, [ChatMessage(role="user", content=question)])
        answer, follow_ups = split_follow_ups(reply.content)
        print(f"chat     = {question!r} -> {answer[:300]!r}")
        print("refusal  =", is_refusal(answer), "| follow-ups =", follow_ups)
    print("usage    =", usage.snapshot())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", choices=["hf_router", "groq"], default="hf_router")
    asyncio.run(main(parser.parse_args().provider))
