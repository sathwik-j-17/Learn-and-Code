from app.adapters.llm.mock import MockLlmClient
from app.adapters.llm.openai_compatible import OpenAICompatibleLlmClient
from app.core.settings import Settings


def build_llm_client(settings: Settings):
    if settings.use_mock_llm or settings.llm_provider == "mock":
        return MockLlmClient()
    if settings.llm_provider == "openai_compatible":
        return OpenAICompatibleLlmClient(settings)
    raise ValueError(f"Unsupported LLM_PROVIDER: {settings.llm_provider}")
