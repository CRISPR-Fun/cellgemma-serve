#!/usr/bin/env bash
# Local development launcher (no Docker): starts model_server (or the mock engine) and
# the web app, mirroring start-script.sh. Usage:
#
#   scripts/run_dev.sh                     # mock engine, http://127.0.0.1:18792
#   CELLGEMMA_ENGINE=transformers CELLGEMMA_PRECISION=int8 scripts/run_dev.sh   # real model
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -x .venv/bin/python ]; then
  echo "Setting up the environment (uv sync --extra dev) ..."
  uv sync --extra dev
fi
PY=.venv/bin/python

ENGINE="${CELLGEMMA_ENGINE:-mock}"
if [ "$ENGINE" = "mock" ]; then
  export CELLGEMMA_BACKEND=mock
  echo "MOCK engine — output is synthetic, not predictions."
else
  export CELLGEMMA_BACKEND=openai-server
  MODEL_DIR="${CELLGEMMA_MODEL_DIR:-models/cellgemma-e4b}"
  if [ ! -f "$MODEL_DIR/config.json" ]; then
    echo "Model not found at $MODEL_DIR. Download it first:"
    echo "  $PY scripts/download_model.py --local-dir models/cellgemma-e4b"
    exit 1
  fi
  echo "Starting model server ($ENGINE, ${CELLGEMMA_PRECISION:-int8}) ..."
  $PY -m model_server --model-dir "$MODEL_DIR" --precision "${CELLGEMMA_PRECISION:-int8}" \
    --host 127.0.0.1 --port 18790 &
  EPID=$!
  trap 'kill "$EPID" 2>/dev/null || true' INT TERM EXIT
  ready=0
  for _ in $(seq 1 "${CELLGEMMA_ENGINE_READY_TIMEOUT_S:-900}"); do
    if $PY -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:18790/v1/models', timeout=3).status==200 else 1)" 2>/dev/null; then
      ready=1; break
    fi
    sleep 1
  done
  [ "$ready" = "1" ] || { echo "Model server failed to become ready."; exit 1; }
  echo "Model server ready."
fi

export CELLGEMMA_DATA_DIR="${CELLGEMMA_DATA_DIR:-data}"
exec .venv/bin/uvicorn service.app.main:app --host 127.0.0.1 --port 18792 --reload