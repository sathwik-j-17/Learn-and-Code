"""Compatibility shim: production traffic goes through LlmRouter."""

from app.adapters.llm.router import LlmRouter as FallbackLlmClient

__all__ = ["FallbackLlmClient"]
