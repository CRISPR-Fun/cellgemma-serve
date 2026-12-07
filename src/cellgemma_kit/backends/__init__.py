"""Generation backends.

* ``openai-server``: the ``model_server`` process the web app runs (CPU inference).
* ``mock``: fake output for tests and UI development.

No backend in this package imports torch or any inference engine; the engine lives in the
separate ``model_server`` package so the web app and this toolkit stay lightweight.
"""

from __future__ import annotations

from typing import Any

from .base import Backend, Generation, SamplingConfig
from .mock import MockBackend
from .openai_server import OpenAIServerBackend

BACKENDS = {
    "openai-server": OpenAIServerBackend,
    "mock": MockBackend,
}


def make_backend(kind: str = "auto", **kwargs: Any) -> Backend:
    """Create a backend by name.

    * ``openai-server``: the model server at ``CELLGEMMA_SERVER_URL`` (started by
      ``start-script.sh`` in the deployed container, or ``python -m model_server`` locally).
    * ``mock``: fake output for trying the code without a model. NOT predictions.
    * ``auto``: ``openai-server`` if a server is reachable, otherwise an error explaining
      how to start one (or to use ``mock``). There is no in-process engine in the toolkit:
      the model is always served by ``model_server`` so there is exactly one copy in memory.
    """
    if kind == "auto":
        server = OpenAIServerBackend(**kwargs)
        if server.is_running():
            return server
        server.close()
        raise RuntimeError(
            "No model server is reachable at "
            f"{(kwargs.get('base_url') or __import__('os').environ.get('CELLGEMMA_SERVER_URL') or 'http://127.0.0.1:18790/v1')}. "
            "Start one with `python -m model_server --model-dir <model folder>`, "
            "or pass kind='mock' for tests.")
    try:
        cls = BACKENDS[kind]
    except KeyError as exc:
        raise ValueError(f"Unknown backend {kind!r}. Choose from: auto, {', '.join(BACKENDS)}") from exc
    return cls(**kwargs)


__all__ = [
    "Backend",
    "Generation",
    "SamplingConfig",
    "OpenAIServerBackend",
    "MockBackend",
    "make_backend",
]