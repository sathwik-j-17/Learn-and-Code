from collections.abc import Sequence

from app.adapters.collectors.base import stub_item
from app.domain.entities import CollectedItem
from app.domain.enums import SourceType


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
