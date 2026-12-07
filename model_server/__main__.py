"""Start the CellGemma model server.

Local development (real model)::

    python -m model_server --model-dir models/cellgemma-e4b --precision int8

In the deployed container ``start-script.sh`` runs exactly this, then starts the web
app only once ``/v1/models`` answers.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model-dir", default=os.environ.get("CELLGEMMA_MODEL_DIR"),
                    help="Folder with the google/cellgemma-e4b snapshot (default: CELLGEMMA_MODEL_DIR, "
                         "then models/cellgemma-e4b in the repository or ~/models)")
    ap.add_argument("--engine", choices=["transformers", "mock"],
                    default=os.environ.get("CELLGEMMA_ENGINE", "transformers"),
                    help="transformers = real CPU inference; mock = deterministic fake output (tests)")
    ap.add_argument("--precision", choices=["bf16", "int8", "int4"],
                    default=os.environ.get("CELLGEMMA_PRECISION", "int8"),
                    help="bf16 ~15.5 GB RAM (full precision); int8 ~8.5 GB (default); int4 ~4.5 GB (exploration only)")
    ap.add_argument("--host", default=os.environ.get("CELLGEMMA_SERVER_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("CELLGEMMA_SERVER_PORT", "18790")))
    ap.add_argument("--max-model-len", type=int, default=int(os.environ.get("CELLGEMMA_MAX_MODEL_LEN", "16384")))
    ap.add_argument("--threads", type=int, default=None, help="PyTorch intra-op threads (default: all cores)")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s",
                        stream=sys.stderr)
    log = logging.getLogger("model_server")

    from . import create_engine
    from .server import create_app

    if args.engine == "transformers":
        if not args.model_dir:
            from cellgemma_kit.paths import default_model_dir
            args.model_dir = default_model_dir()
        if not args.model_dir:
            log.error("No model directory. Pass --model-dir or set CELLGEMMA_MODEL_DIR "
                      "(download with: python scripts/download_model.py --local-dir models/cellgemma-e4b)")
            return 1
        engine = create_engine("transformers", precision=args.precision,
                               max_model_len=args.max_model_len, torch_threads=args.threads)
        engine.load(args.model_dir)
    else:
        engine = create_engine("mock")
        log.warning("Starting with the MOCK engine: output is synthetic, not predictions.")

    app = create_app(engine)
    log.info("Engine ready: %s", engine.describe())
    import uvicorn
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())