import logging
from collections.abc import Sequence

from app.domain.entities import (
    ChatMessage,
    ChatReply,
    CollectedItem,
    ExplanationResult,
    RawItemRecord,
)
from app.domain.ports import LlmClient

logger = logging.getLogger(__name__)


class FallbackLlmClient:
    """Try providers in order (e.g. HF router → Groq); first success wins."""

    def __init__(self, clients: Sequence[LlmClient]) -> None:
        if not clients:
            raise ValueError("FallbackLlmClient needs at least one client")
        self._clients = list(clients)
        self.name = getattr(self._clients[0], "name", "llm")
        self.model = getattr(self._clients[0], "model", "")

    @property
    def chain(self) -> list[str]:
        return [f"{getattr(c, 'name', '?')}:{getattr(c, 'model', '?')}" for c in self._clients]

    async def explain(self, item: CollectedItem | RawItemRecord) -> ExplanationResult:
        last: Exception | None = None
        for client in self._clients:
            try:
                return await client.explain(item)
            except Exception as exc:  # noqa: BLE001
                last = exc
                logger.warning(
                    "llm_fallback op=summary provider=%s failed: %s",
                    getattr(client, "name", "?"),
                    type(exc).__name__,
                )
        raise RuntimeError("All LLM providers failed") from last

    async def chat(self, system_prompt: str, messages: Sequence[ChatMessage]) -> ChatReply:
        last: Exception | None = None
        for client in self._clients:
            try:
                return await client.chat(system_prompt, messages)
            except Exception as exc:  # noqa: BLE001
                last = exc
                logger.warning(
                    "llm_fallback op=chat provider=%s failed: %s",
                    getattr(client, "name", "?"),
                    type(exc).__name__,
                )
        raise RuntimeError("All LLM providers failed") from last
