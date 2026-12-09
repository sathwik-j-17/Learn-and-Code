import json
import logging
from typing import Any

import httpx

from app.adapters.llm.prompts import PROMPT_VERSION, SYSTEM_PROMPT, build_user_prompt, item_text
from app.core.settings import Settings
from app.domain.entities import CollectedItem, ExplanationResult, RawItemRecord
from app.domain.enums import Category

logger = logging.getLogger(__name__)


class OpenAICompatibleLlmClient:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def explain(self, item: CollectedItem | RawItemRecord) -> ExplanationResult:
        if not self._settings.llm_api_key:
            raise RuntimeError("LLM_API_KEY is required when USE_MOCK_LLM=false")

        payload = {
            "model": self._settings.llm_model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": build_user_prompt(
                        item.title, item.url, item.source_name, item_text(item)
                    ),
                },
            ],
        }
        headers = {
            "Authorization": f"Bearer {self._settings.llm_api_key}",
            "Content-Type": "application/json",
        }
        url = f"{self._settings.llm_base_url.rstrip('/')}/chat/completions"

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()

        content = data["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        return self._to_result(parsed, model=self._settings.llm_model)

    def _to_result(self, parsed: dict[str, Any], model: str) -> ExplanationResult:
        category_raw = str(parsed.get("category", "Other"))
        try:
            category = Category(category_raw)
        except ValueError:
            category = Category.OTHER

        relevance = float(parsed.get("relevance_score", 0.5))
        relevance = max(0.0, min(1.0, relevance))

        return ExplanationResult(
            title=str(parsed.get("title", "")).strip() or "Untitled",
            summary_30s=str(parsed.get("summary_30s", "")).strip(),
            problem=str(parsed.get("problem", "")).strip(),
            how_it_works=str(parsed.get("how_it_works", "")).strip(),
            why_it_matters=str(parsed.get("why_it_matters", "")).strip(),
            who_should_care=str(parsed.get("who_should_care", "")).strip(),
            category=category,
            deep_dive=str(parsed.get("deep_dive", "")).strip(),
            uncertainty_notes=str(parsed.get("uncertainty_notes", "")).strip(),
            relevance_score=relevance,
            model=model,
            prompt_version=PROMPT_VERSION,
        )
