# Handoff
**Status: pre-first-deploy · Dated 2026-12-07**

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
- ✅ Repo live: https://github.com/CRISPR-Fun/cellgemma-serve (public)

## Left (in order)

1. **P0 spike finish** (needs the 15.6 GB model on a 12-vCPU machine): load int8/bf16,
   measure load time + peak RSS + tok/s + signed-gene fraction; fill `docs/PERF.md`;
   confirm (or kill) the int8 default per the kill criteria in PLAN.md §5.2.
2. **Docker build + `docker_smoke.sh` green** on linux/amd64 (Docker Desktop or CI).
3. **Send the serve@ email** (draft in DEPLOY.md §1) — hardware 12 vCPU/24 GB + 20 GB volume
   (+ optional 2 GB ingress).
4. **Platform setup + weights upload** (DEPLOY.md §2–3) — ~20 min of clicking after approval.
5. **GitHub environment** (DEPLOY.md §4): `DOCKERHUB_USERNAME/DOCKERHUB_IMAGE/SERVE_APP_ID`
   vars + `DOCKERHUB_TOKEN`/`SERVE_EMAIL/SERVE_PASSWORD` secrets.
6. **First deploy** (DEPLOY.md §5) + checklist; set visibility Public; record DOI.
7. **P4 hardening**: rollback drill, rate limiting on, 2 GB uploads if approved,
   optional UI rebrand with SciLifeLab design tokens.

## Credentials & access (for the operator)

| What | Where |
|---|---|
| GitHub (org admin) | MubasherMohammed, `gh` CLI logged in |
| Serve account | operator's institutional login (SERVE_EMAIL/PASSWORD → Actions secrets) |
| HF model | ungated, no token needed (pinned revision in `scripts/download_model.py`) |

## Things to watch

- GitHub CI runs on first push to `main` — if the `e2e` job's npm cache path or the docker
  job's torch-CPU install misbehaves on ubuntu-latest, that's the first thing to look at.
- The `e2e` job needs `e2e/package-lock.json` committed (it is).
- Serve form selectors in `deploy.mjs` may need a nudge if the platform UI changes.
- First CI `real-assets` job downloads 144 MB from HF — rate limits on anonymous access
  are the only realistic flake; a cached `HF_TOKEN` (read-only) would remove it.