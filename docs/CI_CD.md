# CI/CD
**Status: implemented, awaiting first CI run · Dated 2026-12-07**

Blueprint: the Mechanome (MM_app) production pipeline — the same shape that has deployed
`mechanome.serve.scilifelab.se` through repeated releases. Same Docker Hub registry
choice, adapted for a model-heavy app (weights never enter CI).

## Trigger → artifact map

```
PR  ──────────────► ci.yml (4 jobs, all must pass)
merge to main ────► ci.yml + deploy-serve-image.yml (parallel)
                      deploy-serve-image.yml:
                        publish-image  → mobasherbarsi/cellgemma-serve:<YYYYMMDD-HHMMSS-sha7>
                                         (only after the 12-check runtime smoke passes)
                        deploy-serve   → Playwright form update of the Serve app → health poll (30 min)
                        cleanup        → delete every Docker Hub tag except the newest
workflow_dispatch (input image_tag) ──► same pipeline, skip build+push (rollback path)
```

Traceability chain (recorded in OPS.md release log):
`commit sha → CI run → deploy run → Docker Hub tag + digest → Serve app id → live URL → smoke result`.

## ci.yml (PR + main)

| Job | What it proves | Weights |
|---|---|---|
| `backend` | `uv sync --extra dev` + `pytest -q` — 60 offline tests: prompt byte-exactness, NumPy decoder, pipeline, resumable screens, full service surface (mock), model-server contract (wrapping, stop tokens, usage, determinism, serialization) | none, no torch |
| `real-assets` | downloads the **144 MB helper files only** (pinned revision) and runs `test_real_assets.py`: the **4,128 / 4,484 golden token counts**, single `<bos>`, chat-template ≡ `wrap_turn`, bundled-cell normalization invariants | helpers only |
| `e2e` | boots the app in mock mode, Playwright (chromium) drives the real UI: tabs, mock prediction, prompt preview, screens tab | none |
| `docker` | builds `Dockerfile.serve` for `linux/amd64` (compile + packaging gate) | none |

Design rule: **the 15.6 GB of weights never touch CI** — token-count regressions are
caught from the helpers (144 MB) instead, and model-mode checks run pre-deploy on
hardware that can hold the model (local Docker / the server itself).

## deploy-serve-image.yml (main + manual)

GitHub Actions **environment `cellgemma-serve`** is the single home of registry vars and
Serve credentials (see DEPLOY.md §4).

**`publish-image`**
1. fail-fast: missing `DOCKERHUB_USERNAME`/`DOCKERHUB_IMAGE`/`DOCKERHUB_TOKEN` → abort
2. clean generated artifacts (`__pycache__`, `*.pyc`, `models/`, `data/`, `.e2e-data`)
3. resolve Docker Hub API token (access token or password→JWT); **ensure the repository
   exists and is public** (create if missing + force `private:false`) — Serve pulls
   images anonymously, so the repo must stay public
4. **immutable tag** `YYYYMMDD-HHMMSS-<sha7>` (never `:latest`)
5. `bash scripts/docker_smoke.sh` — builds the *real* image, mounts a temp volume
   pre-seeded with the helper files, boots the container, runs **12 HTTP checks**
   (+ a < 4 GB image size guard against CUDA-dep regressions);
   **the image is pushed only when all 12 pass**
6. `build-push-action` (linux/amd64) → export tag + digest, print the digest-pinned ref,
   then verify Serve's exact anonymous-pull path (registry token + manifest → must be 200)

**`deploy-serve`** (needs publish)
- no `SERVE_EMAIL/PASSWORD`/`SERVE_APP_ID` → print manual fallback instructions and stop
- else: headless Chromium logs into Serve, opens the Custom App settings form, fills the
  image field with the new ref, clicks Update, then **hardened health poll** on the live
  URL: `fetch(…, {redirect:'manual'})`, require HTTP 200 + `Content-Type: application/json`
  + body `{"status":"ok"}` — a 302 to the login page (e.g. a silently reset visibility)
  must never count as healthy. 30 s interval, 30 min budget (model cold start included).

**`cleanup-dockerhub-tags`** — lists tags via the Docker Hub API, keeps the newest one,
deletes the rest (the registry would otherwise accumulate an image per merge).

## The 12 smoke checks (mock mode, real image)

1. `GET /` → SPA index · 2. `GET /healthz` → ok · 3. `/v1/info` service+backend ·
4. `/v1/info` mock_mode · 5. `/v1/decoders` (tahoe among 13) · 6. `/v1/controls/bundled` ·
7. `/v1/kg/MYC` · 8. `/v1/prompt` wrapped-prompt check · 9. `/v1/predict` mock genes ·
10. 3-row screen job completes + `summary.csv` downloads · 11. job file path traversal → 404 ·
12. foreign `Host` → 403

Run locally any time: `PLATFORM=linux/arm64 bash scripts/docker_smoke.sh` (Apple silicon).