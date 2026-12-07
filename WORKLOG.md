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
    publishes on the next green run.12. Registry switched GHCR → Docker Hub (operator decision; GHCR org packages are created
    *private* and CI's GITHUB_TOKEN got 404/403 on the visibility PATCH — no packages
    scopes locally either). New deploy workflow (MM_app pattern): resolves a Docker Hub
    API token, auto-creates `mobasherbarsi/cellgemma-serve` as public, forces
    `private:false`, builds (smoke 12/12 first), pushes the immutable tag, then verifies
    Serve's exact anonymous-pull path (registry token + manifest → must be 200) and
    fails the run otherwise; tag-cleanup keeps the newest. Env vars
    `DOCKERHUB_USERNAME`/`DOCKERHUB_IMAGE` set on the `cellgemma-serve` environment;
    `DOCKERHUB_TOKEN` secret still owed by the operator (runs fail at the fail-fast
    config check until then — expected).
13. Image slimmed **17.6 GB → ~3.3 GB** (1.2 GB on disk). Root cause: `uv pip compile`
    without the PyTorch CPU index resolved torch from PyPI's CUDA build and pinned 16
    `nvidia-*` deps + triton (4.3 GB) into a CPU image. Pins regenerated with
    `--extra-index-url https://download.pytorch.org/whl/cpu` → `torch==2.15.0+cpu`,
    zero CUDA packages. Permanent guard: `docker_smoke.sh` fails if the built image
    exceeds 4 GB. `requirements/README.md` documents the resolver requirement.
14. Real-model verification in Docker: `docker compose up --build` (mounts `./models`
    read-only at `/home/data`) booted the actual int8 engine inside the container
    (backend `openai-server`, 13 decoders, UI + predictions). Also cleared a stale
    mock-mode uvicorn left from E2E runs that shadowed 127.0.0.1:18792 (the
    nohup/`$!` wrapper gotcha — check `lsof` for the real listener before killing).
15. Serve hardware feasibility settled (docs/DEPLOY.md §0–1): the default 2 vCPU/4 GB
    tier cannot hold any precision (4-bit *weights* alone are 4.5 GB); MLX is
    Apple-only so the Mac 8-bit/4-bit table doesn't transfer; SciLifeLab OpenLLM is a
    general-purpose catalog, not a substitute — CellGemma must run in-container
    (its weights/decoders/controls are the app's function). serve@ email rewritten
    with the tier ladder A40 (preferred; docs FAQ confirms A40s, time-sliced) →
    12 vCPU/24 GB → absolute minimum 4 vCPU/16 GB running int4 (already implemented
    in the engine, exploration-only quality) + 20 GB volume + optional 2 GB ingress.
16. **PAUSED 2026-12-07** — operator is evaluating alternative hosting options.
    Cleanup performed: `docker compose down`, all local `cellgemma-serve-*` images
    removed, build cache pruned (~18.7 GB), ports 18790/18792 free. The 15.6 GB model
    stays on disk at `models/cellgemma-e4b` (gitignored; verified intact, pinned
    revision). Resumption: `docs/HANDOFF.md` → "Left (in order)".
17. Automatic package deployment stopped (operator request): removed the `push:` trigger
    from `deploy-serve-image.yml` — it now runs only on manual workflow dispatch (CI
    test runs are unaffected and stay on). Resumption = re-add the two-line push
    trigger (comment in the file header).
18. Google's official Space app validated locally (cloned to `../cellgemma-hf-space`):
    `google/cellgemma` HF Space (Gradio + custom FastAPI studio, transformers+torch,
    MPS on Mac). Patched `engine.py` minimally so `CELLGEMMA_MODEL_ID` accepts a local
    directory (`_fetch_file`: local path if a dir, else `hf_hub_download`) — the
    already-downloaded 15.6 GB was reused, no re-download. Ran with the local model:
    - Model load: 15.5 GB bf16 → MPS in ~60 s
    - API checks pass: bootstrap (5 presets, 19,881 KG genes, tahoe 19,720-gene baseline
      ≡ ours), RDKit molecule (panobinostat OK), STRING gene graph (MYC 10 partners)
    - **Golden parity: prompt tokenizes to exactly 4,128 tokens in Google's own app —
      independent confirmation our ported prompt builder is byte-exact**
    - End-to-end prediction (panobinostat 0.5 µM, tahoe cell 0, greedy, 180 tokens):
      90/90 signed gene tokens, plausible HDACi response (HSP90AA1/H3-3B/H1-0/TOP2A
      up; MDM2/SMAD3 down)
    - Performance note: official app on MPS bf16 (eager attention) ≈ 0.5 tok/s, 186 s
      for the 180-token request — *slower* than our int8 CPU port (0.73 tok/s)
19. Model weights deleted from this machine (operator request, 2026-12-07):
    `models/cellgemma-e4b` (15 GB) removed to free space during the pause. Re-download
    on resume: `.venv/bin/python scripts/download_model.py --local-dir
    models/cellgemma-e4b` (pinned revision `6212145e0131d3744171739ea5232afc6aaa7c76`).
    HANDOFF.md item 0 now leads with this. The HF Space clone
    (`../cellgemma-hf-space`) remains as a reference (its test venv was
    removed; recreate with `uv venv .venv --python 3.12 && uv pip install -r requirements.txt`).
20. Final cleanup (operator request, 2026-12-07): killed the orphaned Space app
    (the earlier SIGTERM hit the shell wrapper; the python child kept serving 7860);
    removed test artifacts from `cellgemma-serve/` (`data/` logs+sqlite from local
    runs, `__pycache__`, `.pytest_cache`) and the Space clone's 1 GB test venv.
    Kept: `cellgemma-serve/.venv` (the resume command depends on it), the Space
    clone + `cellgemma-mlx` (14 MB upstream reference), all docs. Docker state was
    already empty (no containers/images/volumes/networks). Unrelated user process
    `~/Downloads/SR_app/run_app.py` (Nov 30) left untouched.
