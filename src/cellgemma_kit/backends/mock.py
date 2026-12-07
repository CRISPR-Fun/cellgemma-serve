"""Mock backend: fake, CellGemma-shaped output without a model.

For tests, CI and UI development on machines without the model. Results are labelled
``backend: mock`` everywhere; they are NOT predictions.
"""

from __future__ import annotations

import random
import re
from typing import Any

from .base import Generation, SamplingConfig


class MockBackend:
    """Produces fake, CellGemma-shaped output from genes in the prompt."""

    name = "mock"

    def __init__(self, seed: int = 0) -> None:
        self.seed = seed

    def generate(self, prompts: list[str], n: int, sampling: SamplingConfig) -> list[list[Generation]]:
        results = []
        for i, prompt in enumerate(prompts):
            match = re.search(r"Source: (.*)\n", prompt)
            genes = match.group(1).split() if match else ["GAPDH", "ACTB"]
            gens = []
            for r in range(n):
                rng = random.Random(f"{self.seed}-{sampling.seed}-{prompt[-64:]}-{i}-{r}")
                k = min(len(genes), max(1, sampling.max_new_tokens // 2))
                picked = rng.sample(genes, k=min(k, len(genes)))
                tokens = [("+" if j % 2 == 0 else "-") + g for j, g in enumerate(picked)]
                gens.append(Generation(" ".join(tokens), 2 * len(tokens), "stop"))
            results.append(gens)
        return results

    def describe(self) -> dict[str, Any]:
        return {"backend": self.name, "warning": "mock output - not real predictions"}