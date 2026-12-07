"""Contract tests for the model_server HTTP surface (no torch, no model weights).

These pin the exact contract the web app's OpenAIServerBackend speaks, using a spy
engine that records what it receives:

* the prompt arrives wrapped with the Gemma 4 turn template
* one user message only, OpenAI-shaped request/response
* usage reports prompt and completion token counts
* generation is deterministic under a fixed seed
* generation is serialized (one sample at a time)
"""

import concurrent.futures
import threading
import time

import pytest
from fastapi.testclient import TestClient

from model_server import create_engine
from model_server.engine import EngineResult, MockEngine
from model_server.server import SERVED_MODEL, create_app


class SpyEngine(MockEngine):
    """MockEngine that records the wrapped prompt it is asked to generate from."""

    def __init__(self):
        super().__init__()
        self.calls = []
        self.active = 0
        self.max_active = 0
        self.lock = threading.Lock()
        self.delay = 0.0

    def generate(self, wrapped_prompt, *, temperature, top_p, top_k, max_new_tokens, seed):
        with self.lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        try:
            self.calls.append({
                "wrapped_prompt": wrapped_prompt, "temperature": temperature, "top_p": top_p,
                "top_k": top_k, "max_new_tokens": max_new_tokens, "seed": seed,
            })
            if self.delay:
                time.sleep(self.delay)
        finally:
            with self.lock:
                self.active -= 1
        return super().generate(wrapped_prompt, temperature=temperature, top_p=top_p, top_k=top_k,
                                max_new_tokens=max_new_tokens, seed=seed)


@pytest.fixture
def engine():
    return SpyEngine()


@pytest.fixture
def client(engine):
    with TestClient(create_app(engine)) as c:
        yield c


PROMPT = "Drug name: Test\nSource: GENE001 GENE002\nTarget: "


def test_models_endpoint_is_the_readiness_probe(client):
    r = client.get("/v1/models")
    assert r.status_code == 200
    assert r.json()["data"][0]["id"] == SERVED_MODEL


def test_chat_completions_wraps_the_prompt_with_the_gemma4_template(client, engine):
    r = client.post("/v1/chat/completions", json={
        "model": SERVED_MODEL,
        "messages": [{"role": "user", "content": PROMPT}],
        "temperature": 0.7, "top_p": 0.95, "top_k": 64, "max_tokens": 128, "seed": 42,
        "stop": ["<turn|>"],
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["object"] == "chat.completion"
    assert body["choices"][0]["finish_reason"] == "stop"
    assert body["choices"][0]["message"]["role"] == "assistant"
    assert body["usage"]["prompt_tokens"] > 0
    assert body["usage"]["completion_tokens"] >= 0

    (call,) = engine.calls
    wrapped = call["wrapped_prompt"]
    # Byte-identical to cellgemma_kit.prompts.wrap_turn: this is the golden prompt path.
    assert wrapped == f"<bos><|turn>user\n{PROMPT}<turn|>\n<|turn>model\n"
    assert call["temperature"] == 0.7 and call["top_p"] == 0.95 and call["top_k"] == 64
    assert call["max_new_tokens"] == 128 and call["seed"] == 42


def test_chat_completions_content_list_is_flattened(client, engine):
    r = client.post("/v1/chat/completions", json={
        "messages": [{"role": "user", "content": [{"type": "text", "text": PROMPT}]}],
        "max_tokens": 64,
    })
    assert r.status_code == 200, r.text
    assert engine.calls[0]["wrapped_prompt"].startswith("<bos><|turn>user\n")


@pytest.mark.parametrize("bad", [
    {"messages": [{"role": "user", "content": "a"}, {"role": "user", "content": "b"}]},  # two messages
    {"messages": [{"role": "system", "content": "a"}]},                                  # not a user message
    {"messages": [{"role": "user", "content": "   "}]},                                  # empty
    {"messages": []},                                                                    # none
])
def test_rejects_non_cellgemma_requests(client, bad):
    r = client.post("/v1/chat/completions", json=bad)
    assert r.status_code == 400


def test_token_counts_are_reported_in_usage(client, engine):
    r = client.post("/v1/chat/completions", json={
        "messages": [{"role": "user", "content": PROMPT}], "max_tokens": 128, "seed": 7})
    usage = r.json()["usage"]
    assert usage["total_tokens"] == usage["prompt_tokens"] + usage["completion_tokens"]
    assert usage["completion_tokens"] > 0


def test_seed_is_deterministic(client):
    body = {"messages": [{"role": "user", "content": PROMPT}], "max_tokens": 128, "seed": 42}
    a = client.post("/v1/chat/completions", json=body).json()
    b = client.post("/v1/chat/completions", json=body).json()
    assert a["choices"][0]["message"]["content"] == b["choices"][0]["message"]["content"]


def test_generation_is_serialized(engine):
    """The lock keeps exactly one sample in flight, no matter how many requests arrive."""
    app = create_app(engine)
    engine.delay = 0.15
    from model_server.server import _ChatRequest, _Message
    make = lambda seed: _ChatRequest(messages=[_Message(role="user", content=PROMPT)], max_tokens=64, seed=seed)

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(app.routes[-1].endpoint, make(i)) for i in range(4)]
        results = [f.result() for f in futures]
    assert all(r["choices"] for r in results)
    assert engine.max_active == 1


def test_engine_value_error_becomes_http_400(engine):
    class ShortContextEngine(SpyEngine):
        def generate(self, wrapped_prompt, **kw):
            raise ValueError("Prompt exceeds the model's context.")

    with TestClient(create_app(ShortContextEngine())) as c:
        r = c.post("/v1/chat/completions", json={"messages": [{"role": "user", "content": PROMPT}]})
    assert r.status_code == 400
    assert "context" in r.json()["detail"]


def test_mock_engine_output_is_cellgemma_shaped():
    result = create_engine("mock").generate(
        f"<bos><|turn>user\nSource: AA BB CC\nTarget: <turn|>\n<|turn>model\n",
        temperature=0.7, top_p=0.95, top_k=64, max_new_tokens=64, seed=1)
    assert result.finish_reason == "stop"
    assert all(t.startswith(("+", "-")) for t in result.text.split())
    assert result.completion_tokens == 2 * len(result.text.split())


def test_unknown_engine_is_rejected():
    with pytest.raises(ValueError, match="Unknown engine"):
        create_engine("cuda")