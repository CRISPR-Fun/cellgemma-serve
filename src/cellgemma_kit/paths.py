"""Find the model files on disk.

One folder matters: the files from ``google/cellgemma-e4b`` — the BF16 weights plus the
helper files (decoders, example control cells, knowledge-graph sentences, tokenizer):
``models/cellgemma-e4b``.

Resolved in this order: the ``CELLGEMMA_MODEL_DIR`` environment variable, then ``models/``
in this repository, then ``~/models``. On SciLifeLab Serve the container mounts the
project volume at ``/home/data`` and ``start-script.sh`` points ``CELLGEMMA_MODEL_DIR``
at ``/home/data/models/cellgemma-e4b``. Nothing here imports torch.
"""

from __future__ import annotations

import os
from pathlib import Path

SOURCE_DIR = "cellgemma-e4b"
LOCAL_SERVER_URL = "http://127.0.0.1:18790/v1"  # the model server (loopback only)
LOCAL_APP_URL = "http://127.0.0.1:18792"  # the web app and its API (local development)


def _bases() -> list[Path]:
    # src/cellgemma_kit/paths.py -> repository root when installed with `pip install -e .`
    return [Path(__file__).resolve().parents[2] / "models", Path.home() / "models"]


def default_model_dir() -> str | None:
    """Folder holding the model (weights + helper files), or None to use the HF cache."""
    env = os.environ.get("CELLGEMMA_MODEL_DIR")
    if env:
        return str(Path(env).expanduser())
    for base in _bases():
        if (base / SOURCE_DIR / "controls_sample.json").is_file():
            return str(base / SOURCE_DIR)
    return None