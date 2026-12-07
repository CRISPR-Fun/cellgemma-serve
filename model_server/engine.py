"""Engine interface: anything that can turn a wrapped CellGemma prompt into text.

Engines receive the prompt *already wrapped* with the Gemma 4 turn template
(``cellgemma_kit.prompts.wrap_turn``) and must stop at ``<turn|>`` (token 106) or
``<eos>`` (token 1). One sample at a time; the server serializes calls with a lock.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable


@dataclass
class EngineResult:
    text: str
    completion_tokens: int
    finish_reason: str  # "stop" | "length"


@runtime_checkable
class Engine(Protocol):
    name: str

    def load(self, model_dir: str) -> None: ...

    def generate(
        self,
        wrapped_prompt: str,
        *,
        temperature: float,
        top_p: float,
        top_k: int,
        max_new_tokens: int,
        seed: int | None,
    ) -> EngineResult: ...

    def describe(self) -> dict[str, Any]: ...


class MockEngine:
    """Deterministic fake engine for tests, CI and UI development (no torch, no model).

    Produces CellGemma-shaped ``+GENE -GENE`` output from the genes listed in the
    prompt's ``Source:`` line. Results are NOT predictions.
    """

    name = "mock"

    def load(self, model_dir: str) -> None:
        return None

    def generate(
        self,
        wrapped_prompt: str,
        *,
        temperature: float,
        top_p: float,
        top_k: int,
        max_new_tokens: int,
        seed: int | None,
    ) -> EngineResult:
        match = re.search(r"Source: (.*)\n", wrapped_prompt)
        genes = match.group(1).split() if match else ["GAPDH", "ACTB"]
        rng = random.Random(f"engine-{seed}-{wrapped_prompt[-64:]}")
        n_genes = min(len(genes), max(1, max_new_tokens // 2))
        picked = rng.sample(genes, n_genes)
        tokens = [("+" if j % 2 == 0 else "-") + g for j, g in enumerate(picked)]
        return EngineResult(" ".join(tokens), 2 * len(tokens), "stop")

    def describe(self) -> dict[str, Any]:
        return {"engine": self.name, "warning": "mock output - not real predictions"}