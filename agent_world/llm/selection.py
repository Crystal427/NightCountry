from __future__ import annotations

import os
from typing import Mapping

from .adapter import GlmAdapter, LLMAdapter
from .mock_adapter import MockLLMAdapter


class LLMSelectionError(RuntimeError):
    """Raised when no usable LLM backend can be constructed."""


def select_adapter(mock: bool = False, env: Mapping[str, str] | None = None) -> LLMAdapter:
    """Pick the LLM adapter for CLI runs.

    mock=True always wins and returns the deterministic MockLLMAdapter.
    Otherwise a live GlmAdapter is returned when GLM_API_KEY is present.
    Anything else is a configuration error, never a silent mock fallback.
    """
    if mock:
        return MockLLMAdapter()
    environment = os.environ if env is None else env
    api_key = environment.get("GLM_API_KEY")
    if api_key:
        return GlmAdapter(api_key=api_key)
    raise LLMSelectionError(
        "No LLM backend selected: pass --mock-llm for the deterministic mock adapter, "
        "or set GLM_API_KEY to run with the live GlmAdapter."
    )
