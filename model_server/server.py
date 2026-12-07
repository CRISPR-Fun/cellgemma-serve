"""The CellGemma model server: the exact 2-endpoint contract the web app speaks.

* ``GET /v1/models`` -> 200 (readiness probe)
* ``POST /v1/chat/completions`` -> one OpenAI-shaped completion

The request carries the *unwrapped* CellGemma prompt in a single user message; this
server applies the Gemma 4 turn wrapper (``cellgemma_kit.prompts.wrap_turn``) so the
token sequence is byte-identical to what Google's reference code sends. Generation is
serialized: one sample at a time, which keeps memory flat and matches the client's
one-request-per-sample behavior.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from cellgemma_kit.prompts import wrap_turn

from .engine import Engine

log = logging.getLogger("model_server")
SERVED_MODEL = "default_model"


class _Message(BaseModel):
    role: str
    content: str | list[Any] = ""


class _ChatRequest(BaseModel):
    model: str = SERVED_MODEL
    messages: list[_Message] = []
    temperature: float = 0.7
    top_p: float = 0.95
    top_k: int = 64
    max_tokens: int = 1024
    stop: list[str] | None = None
    seed: int | None = None


def _content_text(content: str | list[Any]) -> str:
    if isinstance(content, str):
        return content
    parts = []
    for part in content:
        if isinstance(part, dict) and part.get("type") == "text":
            parts.append(str(part.get("text", "")))
        elif isinstance(part, str):
            parts.append(part)
    return "".join(parts)


def _wrapped_len(engine: Engine, wrapped: str) -> int:
    """Token count of the wrapped prompt, for the usage block (and the 4,128 golden check)."""
    tokenizer = getattr(engine, "_tokenizer", None)
    if tokenizer is not None:
        return len(tokenizer.encode(wrapped, add_special_tokens=False))
    # Mock engine: approximate with whitespace tokens (shape only, never asserted).
    return len(wrapped.split())


def create_app(engine: Engine) -> FastAPI:
    app = FastAPI(title="CellGemma model server", version="0.1.0")
    lock = threading.Lock()

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/v1/models")
    def models() -> dict[str, Any]:
        # Readiness probe: the engine is loaded before uvicorn starts, so 200 here
        # means the model is in memory and ready.
        return {"object": "list", "data": [{"id": SERVED_MODEL, "object": "model",
                                            "owned_by": "cellgemma"}]}

    @app.post("/v1/chat/completions")
    def chat_completions(req: _ChatRequest) -> dict[str, Any]:
        if len(req.messages) != 1 or req.messages[0].role != "user":
            raise HTTPException(400, "CellGemma accepts exactly one user message (its structured prompt).")
        prompt = _content_text(req.messages[0].content)
        if not prompt.strip():
            raise HTTPException(400, "Empty prompt.")
        if not (1 <= req.max_tokens <= 12288):
            raise HTTPException(400, "max_tokens must be between 1 and 12,288.")
        wrapped = wrap_turn(prompt)
        t0 = time.time()
        try:
            with lock:  # one sample at a time: flat memory, deterministic serialization
                result = engine.generate(
                    wrapped,
                    temperature=req.temperature,
                    top_p=req.top_p if req.temperature > 0 else 0.0,
                    top_k=req.top_k if req.temperature > 0 else 0,
                    max_new_tokens=req.max_tokens,
                    seed=req.seed,
                )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        prompt_tokens = _wrapped_len(engine, wrapped)
        log.info("chat/completions: prompt=%d tokens, completion=%d tokens, %.1f s",
                 len(prompt), result.completion_tokens, time.time() - t0)
        return {
            "id": "cmpl-cellgemma",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": req.model,
            "choices": [{
                "index": 0,
                "message": {"role": "assistant", "content": result.text},
                "finish_reason": result.finish_reason,
            }],
            # prompt_tokens counts the wrapped prompt; the web app's smoke test asserts
            # the published 4,128 here — a different number means the wrapper is wrong.
            "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": result.completion_tokens,
                      "total_tokens": prompt_tokens + result.completion_tokens},
        }

    return app