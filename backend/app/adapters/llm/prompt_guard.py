"""Groq-hosted Llama Prompt Guard 2: a small classifier for prompt injection / jailbreaks.

Called only for messages the rules pre-filter marked "suspicious", so it stays far inside
the free tier (30 requests/min, 14.4K/day on Groq's free plan, Dec 2026). The model
replies with the attack probability as text (e.g. "0.9995"); a label is also accepted.
Any error returns None and the caller carries on with the other layers.
"""

import logging
import re

import httpx

logger = logging.getLogger(__name__)

_NUMBER = re.compile(r"\d*\.?\d+(?:e-?\d+)?", re.IGNORECASE)
MAX_CHARS = 1500  # the model's context is 512 tokens


class GroqPromptGuard:
    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.groq.com/openai/v1",
        model: str = "meta-llama/llama-prompt-guard-2-86m",
        threshold: float = 0.5,
        timeout_seconds: float = 5.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self._url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self._threshold = threshold
        self._timeout = timeout_seconds
        self._transport = transport
        self.fail_open_count = 0

    async def is_attack(self, text: str) -> bool | None:
        payload = {"model": self.model, "messages": [{"role": "user", "content": text[:MAX_CHARS]}]}
        try:
            async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as c:
                response = await c.post(
                    self._url, json=payload, headers={"Authorization": f"Bearer {self._api_key}"}
                )
                response.raise_for_status()
                content = str(response.json()["choices"][0]["message"].get("content") or "")
        except Exception as exc:  # noqa: BLE001
            self.fail_open_count += 1
            logger.warning(
                "prompt_guard_failed error=%s fail_open_count=%d",
                type(exc).__name__,
                self.fail_open_count,
            )
            return None
        label = content.strip().upper()
        if label in {"MALICIOUS", "JAILBREAK", "INJECTION", "UNSAFE"}:
            return True
        if label in {"BENIGN", "SAFE"}:
            return False
        match = _NUMBER.search(content)
        if match is None:
            return None
        return float(match.group(0)) >= self._threshold
