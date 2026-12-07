#!/usr/bin/env bash
# Runtime smoke test for the REAL Serve image, run before any push (CI) or manually.
#
# Builds Dockerfile.serve, boots the container in MOCK mode (no model weights needed)
# against a temp /home/data volume pre-seeded with the 144 MB of helper files, then runs
# 12 checks over HTTP. The image is only pushed when all checks pass.
#
#   PLATFORM=linux/amd64 bash scripts/docker_smoke.sh     # CI
#   PLATFORM=linux/arm64 bash scripts/docker_smoke.sh     # Apple silicon dev machine
set -euo pipefail
cd "$(dirname "$0")/.."

PLATFORM="${PLATFORM:-linux/amd64}"
IMAGE="${IMAGE:-cellgemma-serve-smoke}"
PORT="${PORT:-18000}"
B="http://127.0.0.1:$PORT"

VOL="$(mktemp -d)"
CONTAINER="cellgemma-smoke-$$"
TMP="$(mktemp)"
# Job data inside $VOL is written by the container as uid 1000; make everything
# removable by the caller before deleting (deletion needs write on the directory).
trap 'docker rm -f "$CONTAINER" >/dev/null 2>&1 || true; chmod -R a+w "$VOL" 2>/dev/null || true; rm -rf "$VOL" "$TMP" 2>/dev/null || true' EXIT

echo "==> [1/4] Building $IMAGE ($PLATFORM)"
docker build -f Dockerfile.serve --platform "$PLATFORM" -t "$IMAGE" .

# The image must stay slim: the 15.6 GB model is NOT in the image (it lives on the
# volume). A bloated image means CUDA deps (nvidia/*, triton) came back through a
# dependency drift — fail the gate instead of shipping a multi-GB image to Serve.
IMG_GB=$(docker image inspect "$IMAGE" --format '{{.Size}}' | awk '{printf "%.1f", $1/1e9}')
echo "    image size: ${IMG_GB} GB (guard: < 4 GB)"
if ! python3 -c "import sys; sys.exit(0 if float('${IMG_GB}') < 4.0 else 1)"; then
  echo "FAIL  image is ${IMG_GB} GB — check for CUDA dependencies (nvidia/*, triton) in site-packages"
  exit 1
fi

echo "==> [2/4] Seeding helper files into a temp volume (144 MB, pinned revision)"
uv run python scripts/download_model.py --local-dir "$VOL/models/cellgemma-e4b" --helpers-only
# The container runs as uid 1000; mktemp dirs are 700 owned by the caller, so the
# bind mount would be unwritable (the Serve NAS volume is world-writable by design).
chmod 777 "$VOL"

echo "==> [3/4] Starting container in mock mode"
docker run -d --name "$CONTAINER" \
  -v "$VOL:/home/data" \
  -p "$PORT:8000" \
  -e CELLGEMMA_ENGINE=mock \
  -e CELLGEMMA_ALLOWED_HOSTS="127.0.0.1,localhost" \
  "$IMAGE"

echo "    waiting for /healthz (120 s)"
up=0
for _ in $(seq 1 60); do
  if curl -fsS "$B/healthz" 2>/dev/null | grep -q '"ok"'; then up=1; break; fi
  sleep 2
done
if [ "$up" != "1" ]; then
  docker logs "$CONTAINER" | tail -n 40
  echo "FAIL  container did not become healthy"
  exit 1
fi

pass=0; fail=0
check() { # <name> <curl-args...> -> grep the body for the pattern passed in $PATTERN
  name="$1"; shift
  if curl -fsS "$@" > "$TMP" 2>/dev/null && grep -q "$PATTERN" "$TMP"; then
    echo "PASS  $name"; pass=$((pass + 1))
  else
    echo "FAIL  $name"; [ -s "$TMP" ] && head -c 300 "$TMP" | sed 's/^/      /'
    fail=$((fail + 1))
  fi
}
check_403() { # expect 403 (the body check above would also pass on 403s, so be explicit)
  name="$1"; shift
  code=$(curl -s -o "$TMP" -w '%{http_code}' "$@")
  if [ "$code" = "403" ]; then echo "PASS  $name"; pass=$((pass + 1)); else echo "FAIL  $name (got $code)"; fail=$((fail + 1)); fi
}
check_404() {
  name="$1"; shift
  code=$(curl -s -o "$TMP" -w '%{http_code}' "$@")
  if [ "$code" = "404" ]; then echo "PASS  $name"; pass=$((pass + 1)); else echo "FAIL  $name (got $code)"; fail=$((fail + 1)); fi
}

echo "==> [4/4] Running 12 checks"
PATTERN='CellGemma';                 check "01 SPA index served at /"                 "$B/"
PATTERN='"status":"ok"';             check "02 /healthz ok"                           "$B/healthz"
PATTERN='"service": *"cellgemma"';   check "03 /v1/info service + mock backend"       "$B/v1/info"
PATTERN='"mock_mode": *true';        check "04 /v1/info mock_mode true"               "$B/v1/info"
PATTERN='"name": *"tahoe"';          check "05 /v1/decoders lists tahoe (13 total)"   "$B/v1/decoders"
PATTERN='"tahoe"';                   check "06 /v1/controls/bundled has tahoe"        "$B/v1/controls/bundled"
PATTERN='"sentence"';                check "07 /v1/kg/MYC returns a sentence"         "$B/v1/kg/MYC"
PATTERN='<bos><|turn>user';          check "08 /v1/prompt returns wrapped prompt" \
    -X POST -H 'Content-Type: application/json' -d '{"type":"knockdown","genes":["MYC"]}' "$B/v1/prompt"
PATTERN='"top_genes"';               check "09 /v1/predict (mock) returns genes" \
    -X POST -H 'Content-Type: application/json' \
    -d '{"perturbation":{"type":"knockdown","genes":["MYC"]},"sampling":{"replicates":2,"max_new_tokens":64,"seed":1}}' \
    "$B/v1/predict"
# 10: a small screen job completes and its summary.csv downloads
printf 'id,type,name,genes\ng1,knockdown,MYC,MYC\ng2,knockdown,TP53,TP53\ng3,knockdown,BRAF,BRAF\n' > "$VOL/smoke_screen.csv"
if curl -fsS -X POST -F "file=@$VOL/smoke_screen.csv" -F "name=smoke" -F "decoder=tahoe" \
     -F "replicates=1" -F "max_new_tokens=64" "$B/v1/jobs/csv" > "$TMP" 2>/dev/null \
   && JOB=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['id'])" "$TMP" 2>/dev/null) \
   && [ -n "$JOB" ]; then
  done=0
  for _ in $(seq 1 30); do
    if curl -fsS "$B/v1/jobs/$JOB" 2>/dev/null | grep -q '"completed"'; then done=1; break; fi
    sleep 2
  done
  if [ "$done" = "1" ] && curl -fsS "$B/v1/jobs/$JOB/files/summary.csv" 2>/dev/null | grep -q "id"; then
    echo "PASS  10 screen job completes; summary.csv downloads"; pass=$((pass + 1))
  else
    echo "FAIL  10 screen job"; curl -fsS "$B/v1/jobs/$JOB" 2>/dev/null | head -c 300 | sed 's/^/      /'
    fail=$((fail + 1))
  fi
else
  echo "FAIL  10 screen job (could not submit)"; fail=$((fail + 1))
fi
check_404 "11 job file path traversal -> 404" "$B/v1/jobs/job_0000000000000000/files/../request.json"
check_403 "12 foreign Host header -> 403" -H "Host: attacker.example.org" "$B/v1/info"

docker logs "$CONTAINER" 2>&1 | tail -n 5 | sed 's/^/    log: /'
echo
if [ "$fail" != "0" ]; then
  echo "RESULT: FAIL ($fail of $((pass + fail)) checks failed)"
  exit 1
fi
echo "RESULT: PASS (all $pass checks passed)"