#!/bin/sh
# SciLifeLab Serve entrypoint contract: this script must live in the WORKDIR (/app) and is
# what the platform runs as the container's entry point.
#
#   1. verify the model is present on the mounted project volume (never in the image)
#   2. start the CPU model server on loopback and wait until it is ready
#   3. start the web app in the foreground on port 8000
#
# Mock mode (CELLGEMMA_ENGINE=mock) skips the model entirely — used by CI's docker smoke
# test and for UI work without weights.

set -eu

MODEL_DIR="${CELLGEMMA_MODEL_DIR:-/home/data/models/cellgemma-e4b}"
DATA_DIR="${CELLGEMMA_DATA_DIR:-/home/data/data}"
ENGINE="${CELLGEMMA_ENGINE:-transformers}"
PRECISION="${CELLGEMMA_PRECISION:-int8}"
READY_TIMEOUT_S="${CELLGEMMA_ENGINE_READY_TIMEOUT_S:-900}"

if ! mkdir -p "$DATA_DIR/logs" 2>/dev/null; then
    echo "FATAL: cannot create $DATA_DIR/logs — the project volume is not writable by uid 1000." >&2
    ls -ld /home/data 2>&1 | sed 's/^/       /' >&2
    exit 1
fi
export CELLGEMMA_MODEL_DIR="$MODEL_DIR"
export CELLGEMMA_DATA_DIR="$DATA_DIR"
export HF_HUB_OFFLINE=1  # production: never reach the network for model files

if [ "$ENGINE" = "mock" ]; then
    echo "MOCK mode: no model loaded. Output is synthetic, not predictions."
    export CELLGEMMA_BACKEND=mock
else
    if [ ! -f "$MODEL_DIR/config.json" ]; then
        echo "FATAL: model not found at $MODEL_DIR." >&2
        echo "Upload the weights through the Serve File Manager — see docs/DEPLOY.md, section 'Weights'." >&2
        exit 1
    fi
    if [ -f "$MODEL_DIR/manifest.sha256" ]; then
        echo "Verifying model integrity against manifest.sha256 ..."
        if ! /app/.venv/bin/python - "$MODEL_DIR" <<'PY'
import hashlib, pathlib, sys
base = pathlib.Path(sys.argv[1])
bad = []
for line in (base / "manifest.sha256").read_text().splitlines():
    line = line.strip()
    if not line:
        continue
    digest, name = line.split(maxsplit=1)
    p = base / name.strip().lstrip("*")
    actual = hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "missing"
    if actual != digest:
        bad.append(f"{name}: expected {digest}, got {actual}")
if bad:
    print("\n".join(bad), file=sys.stderr)
    sys.exit(1)
print("manifest OK")
PY
        then
            echo "FATAL: model files do not match the manifest — re-upload from the pinned revision." >&2
            exit 1
        fi
    fi

    echo "Starting CPU model server (precision=$PRECISION) ..."
    /app/.venv/bin/python -m model_server \
        --model-dir "$MODEL_DIR" \
        --precision "$PRECISION" \
        --host 127.0.0.1 --port 18790 >>"$DATA_DIR/logs/engine.log" 2>&1 &
    ENGINE_PID=$!
    trap 'kill "$ENGINE_PID" 2>/dev/null || true' INT TERM

    echo "Waiting for the model to load (cold start is a few minutes: NAS read + quantize; up to ${READY_TIMEOUT_S}s) ..."
    ready=0
    i=0
    while [ "$i" -lt "$READY_TIMEOUT_S" ]; do
        if /app/.venv/bin/python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:18790/v1/models', timeout=3).status==200 else 1)" 2>/dev/null; then
            ready=1
            break
        fi
        if ! kill -0 "$ENGINE_PID" 2>/dev/null; then
            echo "FATAL: model server died during startup. Last log lines:" >&2
            tail -n 40 "$DATA_DIR/logs/engine.log" >&2 || true
            exit 1
        fi
        i=$((i + 1))
        sleep 1
    done
    if [ "$ready" != "1" ]; then
        echo "FATAL: model server was not ready after ${READY_TIMEOUT_S}s. See $DATA_DIR/logs/engine.log" >&2
        exit 1
    fi
    echo "Model server ready (pid $ENGINE_PID)."
    export CELLGEMMA_BACKEND=openai-server
fi

# The app answers its own host plus the Serve platform's host names (start-script exports
# nothing here that Serve cannot change; the middleware also accepts *.serve.scilifelab.se).
echo "Starting web app on 0.0.0.0:8000 ..."
exec /app/.venv/bin/uvicorn service.app.main:app --host 0.0.0.0 --port 8000