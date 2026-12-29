"""Optional gateway classifier returning an attack probability or a safety label."""

import logging
import re

import httpx

logger = logging.getLogger(__name__)

_NUMBER = re.compile(r"\d*\.?\d+(?:e-?\d+)?", re.IGNORECASE)
MAX_CHARS = 1500  # the model's context is 512 tokens


class GatewayPromptGuard:
    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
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
            logger.warning("prompt_guard_failed error=%s", type(exc).__name__)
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
