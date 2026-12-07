# Handoff
**Status: PAUSED 2026-12-07 — operator is evaluating alternative hosting options. Everything
is built, tested and documented; nothing is in-flight. Resume from "Left (in order)" below.
· Dated 2026-12-07**

What this is, what's done, what's left, and who does what.

## The one-paragraph version

DeepMind's CellGemma (a perturbation→gene-expression model) runs as a public web app on
SciLifeLab Serve. The Mac/MLX app (`cellgemma-mlx`) was ported to Linux CPU: the MLX model
server became `model_server/` (transformers + PyTorch CPU, int8 default) behind the same
2-endpoint HTTP contract; everything else (prompts, NumPy decoder, 13 decoders, FastAPI app,
screens, tests) is unchanged. CI/CD follows the Mechanome production blueprint.

## Done (this repo)

- ✅ Port complete: `src/cellgemma_kit` (MLX-free), `service/` web app, `model_server/` CPU engine
- ✅ 60 offline tests + real-asset golden token counts (4,128/4,484) + model-server contract
  tests + 4 Playwright E2E tests — all green locally
- ✅ Serve-contract image: `Dockerfile.serve` (uid 1000, port 8000, HEALTHCHECK, no weights)
  + `start-script.sh` (manifest verify → engine → readiness gate → app)
- ✅ CI/CD: `ci.yml` (4 jobs), `deploy-serve-image.yml` (smoke-before-push → Docker Hub → Playwright
  Serve-form deploy → tag cleanup), 12-check `docker_smoke.sh`
- ✅ Ops docs: DEPLOY / CI_CD / OPS / PERF; upload bundling with sha256 manifest
- ✅ Repo live: https://github.com/CRISPR-Fun/cellgemma-serve (public); CI green (4/4 jobs)
- ✅ **P0 spike complete** (local 8-core ARM, full 15.6 GB model, int8): 4,128-token golden
  parity, 100% signed output tokens, 8/8 HDACi markers, peak RSS 9.2 GB — int8 stays default
  (all kill criteria in PLAN.md §5.2 pass; numbers in `docs/PERF.md`)
- ✅ **Docker smoke 12/12 green** locally (arm64) and in CI (amd64) on the real image
- ✅ **Slim image**: 17.6 GB → ~3.3 GB (CUDA-dep bloat from torch PyPI wheels removed;
  `torch==2.15.0+cpu` pinned; `< 4 GB` size guard in `docker_smoke.sh` fails CI on regression)
- ✅ **Real-model verification in Docker**: compose stack booted the actual int8 engine from
  the volume (backend `openai-server`, 13 decoders, UI serving predictions)
- ✅ **Registry: Docker Hub** (`mobasherbarsi/cellgemma-serve`) per operator choice — CI
  auto-creates the repo as public, forces `private:false`, and verifies Serve's exact
  anonymous-pull path before the run passes; env vars `DOCKERHUB_USERNAME/IMAGE` set
- ✅ **Hardware feasibility settled** (docs/DEPLOY.md §0–1): Serve's default 2 vCPU/4 GB
  tier cannot hold any precision (4-bit weights alone = 4.5 GB); OpenLLM is *not* a
  substitute (general-purpose catalog; CellGemma must run in-container); serve@ email draft
  carries the full tier ladder: A40 → 12 vCPU/24 GB → minimum 4 vCPU/16 GB (int4)

## Left (in order)

0. **PAUSED** — operator is looking for alternative hosting options. If Serve is abandoned:
   the image, `start-script.sh` and CI are portable (any Docker host + volume works); the
   Serve-specific surface is the Playwright deployer + the serve@ email only.
   **The 15.6 GB model was deleted from this machine (2026-12-07, operator request) —
   re-download it first on resume:**
   `.venv/bin/python scripts/download_model.py --local-dir models/cellgemma-e4b`
   (pinned revision `6212145e…`, writes `.cellgemma_revision`; `--helpers-only` fetches
   just the ~144 MB of non-weight files, e.g. for a CI-style check).
1. **Add the `DOCKERHUB_TOKEN` secret** (blocks image publishing): hub.docker.com →
   Settings → Security → New Access Token (Read/Write) → GitHub repo → Settings →
   Environments → `cellgemma-serve` → Secrets. Until then every deploy run fails at its
   fail-fast config check (expected, not a bug). Note: the deploy workflow is currently
   **manual-only** (the `push:` trigger was removed while paused — see the PAUSED comment
   at the top of `.github/workflows/deploy-serve-image.yml`); re-add it to resume
   publish-on-push. CI (`ci.yml`) still runs on every push and is green.
2. **Send the serve@ email** (copy-paste draft in DEPLOY.md §1: A40 → 12 vCPU/24 GB →
   4 vCPU/16 GB minimum + 20 GB volume + optional 2 GB ingress).
3. **Platform setup + weights upload** (DEPLOY.md §2–3) — ~20 min of clicking after approval
   (File Manager upload of `make_upload_bundle.py` output; boot-time sha256 manifest check).
4. **First deploy** (DEPLOY.md §5 checklist) + **P2**: re-run P0 on the real tier, fill the
   x86 rows in `docs/PERF.md`; record tag/digest in `docs/OPS.md`; set visibility Public.
5. **P3 (only if A40 granted)**: GPU image variant — CUDA torch wheel, `device=cuda`;
   ~a day of work.
6. **P4 hardening**: rollback drill, rate limiting on, 2 GB uploads if approved,
   optional UI rebrand with SciLifeLab design tokens.
7. **Optional housekeeping**: delete the superseded private GHCR package
   (github.com/crispr-fun → Packages) — see the note in `docs/OPS.md`.

## Credentials & access (for the operator)

| What | Where |
|---|---|
| GitHub (org admin) | MubasherMohammed, `gh` CLI logged in |
| Serve account | operator's institutional login (SERVE_EMAIL/PASSWORD → Actions secrets) |
| HF model | ungated, no token needed (pinned revision in `scripts/download_model.py`) |

## Things to watch

- CI has run green (4/4 jobs) on repeated pushes, including the amd64 docker smoke — no
  ubuntu-latest surprises materialized.
- The `e2e` job needs `e2e/package-lock.json` committed (it is).
- Serve form selectors in `deploy.mjs` may need a nudge if the platform UI changes.
- First CI `real-assets` job downloads 144 MB from HF — rate limits on anonymous access
  are the only realistic flake; a cached `HF_TOKEN` (read-only) would remove it.