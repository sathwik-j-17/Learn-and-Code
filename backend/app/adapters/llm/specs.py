"""Typed LLM provider and task configuration."""

from pydantic import BaseModel, Field


class TaskParams(BaseModel):
    temperature: float
    max_tokens: int
    json_object: bool = False


class ProviderSpec(BaseModel):
    name: str
    base_url: str
    api_key: str
    model: str
    price_input_per_m: float = 0.0
    price_output_per_m: float = 0.0
    send_reasoning_effort: bool = True
    max_retries: int = 2
    timeout_seconds: float = 60.0
    retry_max_wait_seconds: float = 15.0
    summary: TaskParams = Field(
        default_factory=lambda: TaskParams(temperature=0.2, max_tokens=1000, json_object=True)
    )
    chat: TaskParams = Field(
        default_factory=lambda: TaskParams(temperature=0.4, max_tokens=700, json_object=False)
    )
