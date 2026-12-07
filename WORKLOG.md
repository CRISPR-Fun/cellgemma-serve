# Work Log
_Dated step-by-step change log. Newest last._

## 2026-12-07
1. Researched the three inputs: serve.scilifelab.se platform docs (live), the MM_app
   (Mechanome) reference project (architecture + CI/CD), and the cellgemma-mlx base repo
   (module map, MLX server API contract, memory profile). Output: `research-notes.md`.
2. Inspected the Hugging Face model: `google/cellgemma-e4b` @ `6212145e…` — 3 bf16 shards
   (15.5 GB), Gemma4 42-layer arch with per-layer embeddings, 13 tiny decoders, 144 MB of
   helpers. Quantized the memory options (int8 ≈ 8.5 GB, int4 ≈ 4.5 GB).
3. Wrote `PLAN.md` v1, then ran a 12-point self-critique and revised to v2 (P0 spike with
   kill criteria, 24 GB request, cold-start handling, upload integrity, honest SLAs,
   CI split so weights never enter the pipeline).
4. Ported the codebase into `CRISPR-Fun/cellgemma-serve`:
   - removed: MLX backend, launchd launcher, macOS wrappers, notebooks, Mac docs
   - renamed `MLXServerBackend` → `OpenAIServerBackend` (the contract is OpenAI's, not MLX's)
   - `make_backend("auto")` now errors clearly instead of silently loading a second copy
   - service config: `openai-server` backend, 90 MB upload cap, host-suffix allow-list for
     `*.serve.scilifelab.se`
   - new `model_server/`: `transformers_engine` (bf16/int8/int4, per-shard-friendly), mock
     engine, FastAPI server with the exact 2-endpoint contract, generation lock
   - UI rebranded for hosted deployment (no "this Mac" claims; provenance keeps precision)
5. Tests: 60 offline + 4 real-asset (golden 4,128/4,484 token counts from the real
   tokenizer) + 9 model-server contract + 4 Playwright E2E — all green.
6. Deployment artifacts: `Dockerfile.serve`, `start-script.sh` (manifest verify → engine →
   readiness gate → uvicorn), `docker_smoke.sh` (12 checks), `make_upload_bundle.py`,
   `run_dev.sh`, `docker-compose.yml`, `deploy.mjs` (ported), CI + deploy workflows (GHCR).
7. Repo created and pushed: https://github.com/CRISPR-Fun/cellgemma-serve (public, Apache-2.0).
9. P0 spike completed (local 8-core ARM Mac, full 15.6 GB model, int8):
   - `smoke_test.py` **PASS**: 4,128-token golden check, 100% signed output tokens,
     8/8 known HDACi markers in top 40, decoder LFCs for all 19,720 genes
   - Peak RSS **9.2 GB** (kill criterion ≤ 18 GB) — int8 stays the default
   - 0.73 tok/s decode on this ARM laptop CPU (pessimistic bound; x86 12 vCPU
     re-measured on first Serve deploy in P2)
   - Bugs found & fixed along the way: missing `accelerate` dep (bnb int8),
     `transformers.stopping_criteria` moved in transformers 5.x, image was missing
     `PYTHONPATH=/app/src` (cellgemma_kit not importable), smoke's temp volume
     unwritable by uid 1000
10. Docker smoke: **all 12 checks PASS** on the real image (mock mode, real volume layout).
11. CI/CD fixed through first runs: duplicate step-id in the deploy workflow (workflow-level
    rejection), setup-uv post-run cache-prune flake (replaced with `pip install uv`),
    GHCR environment created with `GHCR_ORG`/`GHCR_IMAGE` vars — first public image
    publishes on the next green run.