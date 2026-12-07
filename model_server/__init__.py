"""model_server: a tiny HTTP server that turns CellGemma prompts into text on CPU.

Exposes exactly the contract ``cellgemma_kit.backends.OpenAIServerBackend`` speaks:

* ``GET  /v1/models`` -> 200
* ``POST /v1/chat/completions`` -> one completion (OpenAI shape)

It wraps the prompt with the Gemma 4 turn template (``cellgemma_kit.prompts.wrap_turn``),
generates one sample at a time behind a lock, and reports token usage — which makes the
reference prompt length (4,128 tokens) checkable end to end. The web app starts this
process in a separate OS process so there is exactly one copy of the model in memory.
"""

from __future__ import annotations

from typing import Any

__version__ = "0.1.0"


def create_engine(name: str, **kwargs: Any):
    """Create an engine by name. Engines import their heavy dependencies lazily."""
    if name == "mock":
        from .engine import MockEngine
        return MockEngine()
    if name == "transformers":
        from .engines.transformers_engine import TransformersEngine
        return TransformersEngine(**kwargs)
    raise ValueError(f"Unknown engine {name!r}. Choose from: transformers, mock")


__all__ = ["create_engine"]