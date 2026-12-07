"""CPU engine built on Hugging Face transformers + PyTorch (CPU wheels).

Loads ``google/cellgemma-e4b`` (``Gemma4ForCausalLM``) from a local snapshot folder —
the same files ``scripts/download_model.py`` fetches, no conversion step.

Precisions (weights dominate memory; see docs/PERF.md for measured numbers):

* ``bf16`` — native dtype, full fidelity, ~15.5 GB in RAM
* ``int8`` — bitsandbytes 8-bit, ~8.5 GB in RAM (the default; matches the 8-bit class
  of the reference Mac deployment)
* ``int4`` — bitsandbytes 4-bit, ~4.5 GB in RAM (exploration only: gene rankings drift)

The model must run in bf16 or fp32 math, never fp16 (fp16 overflows and the model
silently returns empty output).
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Any

from cellgemma_kit.constants import EOT_TOKEN, MODEL_ID

from ..engine import EngineResult

log = logging.getLogger("model_server")

PRECISIONS = ("bf16", "int8", "int4")


class TransformersEngine:
    name = "transformers-cpu"

    def __init__(self, precision: str = "int8", max_model_len: int = 16384, torch_threads: int | None = None) -> None:
        if precision not in PRECISIONS:
            raise ValueError(f"precision must be one of {PRECISIONS}, got {precision!r}")
        self.precision = precision
        self.max_model_len = max_model_len
        self.torch_threads = torch_threads or os.cpu_count() or 1
        self.model_dir: str | None = None
        self.revision: str | None = None
        self._model = None
        self._tokenizer = None
        self._stop_ids: tuple[int, ...] = ()

    # ------------------------------------------------------------------ loading
    def load(self, model_dir: str) -> None:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self.model_dir = str(Path(model_dir).expanduser())
        marker = Path(self.model_dir) / ".cellgemma_revision"
        if marker.is_file():
            self.revision = marker.read_text().strip()
        if not (Path(self.model_dir) / "config.json").is_file():
            raise FileNotFoundError(
                f"No config.json in {self.model_dir}. Download the model first: "
                "python scripts/download_model.py --local-dir models/cellgemma-e4b")

        quantization_config = None
        torch_dtype = torch.bfloat16 if self.precision == "bf16" else torch.float32
        if self.precision in ("int8", "int4"):
            from transformers import BitsAndBytesConfig
            if self.precision == "int8":
                quantization_config = BitsAndBytesConfig(load_in_8bit=True)
            else:
                quantization_config = BitsAndBytesConfig(
                    load_in_4bit=True, bnb_4bit_compute_dtype=torch.float32, bnb_4bit_quant_type="fp4")

        log.info("Loading %s (%s) with %s precision, %d threads ...",
                 MODEL_ID, self.model_dir, self.precision, self.torch_threads)
        t0 = time.time()
        torch.set_num_threads(self.torch_threads)
        self._model = AutoModelForCausalLM.from_pretrained(
            self.model_dir,
            torch_dtype=torch_dtype,
            quantization_config=quantization_config,
            low_cpu_mem_usage=True,
        )
        self._model.eval()
        self._tokenizer = AutoTokenizer.from_pretrained(self.model_dir)
        eot_id = self._tokenizer.convert_tokens_to_ids(EOT_TOKEN)
        eos_id = self._tokenizer.eos_token_id
        if not isinstance(eot_id, int):
            raise RuntimeError(f"Tokenizer has no id for {EOT_TOKEN!r} — wrong tokenizer?")
        self._stop_ids = tuple(sorted({eot_id, eos_id} - {None}))
        log.info("Model loaded in %.1f s (stop token ids: %s)", time.time() - t0, self._stop_ids)

    # ------------------------------------------------------------------ sampling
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
        import torch
        try:  # transformers >= 5
            from transformers.generation.stopping_criteria import StoppingCriteria, StoppingCriteriaList
        except ImportError:  # transformers 4.x
            from transformers.stopping_criteria import StoppingCriteria, StoppingCriteriaList

        class _StopOnTokens(StoppingCriteria):
            def __init__(self, stop_ids: tuple[int, ...]):
                self.stop_ids = set(stop_ids)
                self.triggered = False

            def __call__(self, input_ids, scores, **kwargs) -> bool:
                last = int(input_ids[0, -1])
                if last in self.stop_ids:
                    self.triggered = True
                return self.triggered

        if seed is not None:
            torch.manual_seed(seed)
        input_ids = self._tokenizer.encode(wrapped_prompt, add_special_tokens=False, return_tensors="pt")
        if input_ids.shape[1] + max_new_tokens > self.max_model_len:
            raise ValueError(
                f"Prompt ({input_ids.shape[1]} tokens) + max_new_tokens ({max_new_tokens}) exceeds "
                f"the model's context of {self.max_model_len} tokens.")
        stopper = _StopOnTokens(self._stop_ids)
        do_sample = temperature > 0
        kwargs: dict[str, Any] = dict(
            input_ids=input_ids,
            max_new_tokens=max_new_tokens,
            do_sample=do_sample,
            pad_token_id=self._tokenizer.eos_token_id,
            stopping_criteria=StoppingCriteriaList([stopper]),
            use_cache=True,
        )
        if do_sample:
            kwargs.update(temperature=temperature, top_p=top_p, top_k=top_k)
        t0 = time.time()
        output = self._model.generate(**kwargs)
        new = output[0][input_ids.shape[1]:].tolist()
        while new and new[-1] in self._stop_ids:
            new.pop()
        text = self._tokenizer.decode(new, skip_special_tokens=False).replace(EOT_TOKEN, "").strip()
        log.info("Generated %d tokens in %.1f s (%.2f tok/s)",
                 len(new), time.time() - t0, len(new) / max(1e-9, time.time() - t0))
        return EngineResult(text=text, completion_tokens=len(new),
                            finish_reason="stop" if stopper.triggered else "length")

    # ------------------------------------------------------------------- meta
    def describe(self) -> dict[str, Any]:
        info: dict[str, Any] = {"engine": self.name, "precision": self.precision,
                                "model": MODEL_ID, "model_dir": self.model_dir,
                                "threads": self.torch_threads, "max_model_len": self.max_model_len}
        if self.revision:
            info["revision"] = self.revision
        try:
            import torch
            import transformers
            info["torch"] = torch.__version__
            info["transformers"] = transformers.__version__
        except ImportError:
            pass
        return info