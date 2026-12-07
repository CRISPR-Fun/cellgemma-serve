# Deploying to SciLifeLab Serve
**Status: PAUSED 2026-12-07 — operator is evaluating alternative hosting options. Everything
below is built and current; resume via `HANDOFF.md` → "Left (in order)". · Dated 2026-12-07**

Operational guide for getting `cellgemma.serve.scilifelab.se` live. Pipeline details in
[CI_CD.md](CI_CD.md); day-2 operations in [OPS.md](OPS.md).

## 0. What the platform is (verified 2026-12, serve.scilifelab.se docs)

- Kubernetes PaaS at KTH; deployment is **100 % web UI** (Project → App form). No CLI, no
  compose, **no write API** for app settings — image updates are automated by driving the
  official web form with a headless browser (`scripts/serve-deploy/deploy.mjs`, ported
  from the Mechanome project which has done this in production).
- Your app = one **public Docker image** (`linux/amd64`) + a form entry. The image must
  stay publicly pullable forever (the platform re-fetches it).
- Hard image contract: **non-root uid 1000**, start script in the WORKDIR as entrypoint,
  port **3000–9999** bound to `0.0.0.0`, **unique immutable tag** per deploy (`:latest`
  is never re-pulled). `Dockerfile.serve` + `start-script.sh` satisfy all of it.
- Public apps get **no SSO in front** → internet-facing posture (in-app Host/Origin guard,
  90 MB upload cap, job caps; research-use notice; no sensitive data).
- Persistent volume: RWX NAS, default 1 GB, self-serve 5 GB, **>5 GB requires email**.
  Ephemeral container disk is tiny → weights must live on the volume, loaded at startup.
- **Hardware: the app form offers exactly one option — 2 vCPU / 4 GB.** More (up to
  12 vCPU / 48 GB) and a **1× A40 GPU** are granted only on a *motivated* serve@
  request (docs FAQ confirms A40s are available, time-sliced). 4 GB cannot hold the
  model at all (int8 peak ≈ 9.2 GB) → the §1 request is a hard prerequisite, and the
  A40 (preferred) is what makes Research runs interactive.
- **Why the model must run in-container (and not via OpenLLM):** CellGemma is the
  purpose-trained 4B-parameter perturbation model — its weights, 13 decoders and
  bundled controls *are* the app's function. SciLifeLab OpenLLM hosts general-purpose
  chat models only (e.g. `gemma3-27b`, as the Mechanome app uses for text
  summarization); it cannot run CellGemma, and a general LLM answering CellGemma's
  prompt would fabricate, not predict.
- URL: `https://<subdomain>.serve.scilifelab.se` (TLS at the platform gateway).
  Developing (Private/Project) apps expire after 7 days → publish when done (catalogue + DOI).
- Docs: https://serve.scilifelab.se/docs/application-hosting/other/ · support: serve@scilifelab.se

## 1. Day 1 — email serve@scilifelab.se (send before building further)

> Subject: Hardware + storage request for CellGemma (domain-specific LLM web app)
>
> Hello,
>
> We are deploying a public research web app, **CellGemma** (in silico perturbation
> response prediction), to Serve and would like to request:
>
> 1. **Hardware — preferred: 1× NVIDIA A40 (time-sliced is fine). Fallback:
>    12 vCPU / 24 GB. Absolute minimum: 4 vCPU / 16 GB.**
>    The app *is* an LLM: a purpose-trained 4B-parameter perturbation-response model
>    (google/cellgemma-e4b, Apache 2.0) that must run inside the container — it cannot
>    be substituted by a hosted general-purpose LLM. The default 2 vCPU / 4 GB tier is
>    a hard blocker: even the 4-bit variant's *weights alone* are 4.5 GB, and 8-bit
>    (measured, our default) needs 9–11 GB peak RAM. On the preferred options a
>    3-replicate "Research" prediction (3 × 1,024 generated tokens) takes ~1–3 min on
>    an A40, ~15–30 min on 12 vCPU (served as a queued background job with progress);
>    on the minimum tier the app runs the 4-bit variant (in use ~6–7 GB, exploration
>    quality) with a Quick prediction in ~5–10 min.
> 2. **Project storage: 20 GB** (model weights 15.6 GB + job data growth). The platform
>    docs' large-model pattern (weights on the volume, loaded at startup) requires this.
> 3. **Ingress body limit: 2 GB** (optional, phase 2): the app accepts single-cell
>    `.h5ad` uploads up to ~1.5 GB for control-profile building. Until raised, uploads
>    are capped at 90 MB in-app.
>
> The app will be public (catalogue-listed) with source code at
> https://github.com/CRISPR-Fun/cellgemma-serve and the model at
> https://huggingface.co/google/cellgemma-e4b (Apache 2.0).
>
> Thank you!

Expect a reply within a few working days; approvals parallelize with P2 work.
If an **A40** is granted, the engine needs a one-time GPU image variant (CUDA torch
wheel, `device=cuda` — the engine already abstracts this; ~a day of work, tracked as
P3). Until then the CPU image deploys unchanged and the A40 stays unallocated.

## 2. Platform setup (UI)

1. Register / sign in at https://serve.scilifelab.se.
2. **Create project** `cellgemma` (name: "CellGemma app"). After storage approval,
   extend the project volume to 20 GB (Project → Settings → Storage).
3. **Create app** (Custom / "Other" Docker app):
   | Field | Value |
   |---|---|
   | Subdomain | `cellgemma` (verify it is free; fallback `cellgemma-pert`) |
   | Port | `8000` |
   | Image | `mobasherbarsi/cellgemma-serve:<tag>` (first deploy: any published tag) |
   | Storage | `/home/data (project-vol)` |
   | Hardware | 12 vCPU / 24 GB (per approval) |
   | Visibility | `Link` while testing, `Public` when done |
   | Source URL | https://github.com/CRISPR-Fun/cellgemma-serve |
4. Note the **app ID** from the settings URL
   (`/projects/cellgemma/apps/settings/customapp/<APP_ID>`) → set it as the
   `SERVE_APP_ID` variable on the `cellgemma-serve` GitHub environment (needed by the
   automated deployer).

## 3. Weights (once, ~20 min)

The platform's documented pattern: **upload via the File Manager, never bake into the image.**

```bash
# on your machine (needs the 15.6 GB download):
.venv/bin/python scripts/download_model.py --local-dir models/cellgemma-e4b
.venv/bin/python scripts/make_upload_bundle.py --model-dir models/cellgemma-e4b
# → models/cellgemma-e4b-<rev7>.zip + manifest.sha256 inside
```

On Serve: **Project → File Manager** → upload the zip (resumable; the File Manager is
active 24 h at a time — schedule if needed) → open the built-in **terminal**:

```bash
unzip models/cellgemma-e4b-<rev7>.zip -d models/   # adjust to where unzip lands it
rm models/cellgemma-e4b-<rev7>.zip
chmod -R 775 models/cellgemma-e4b
```

Boot verification: `start-script.sh` checks `config.json` + `manifest.sha256` on every
start — a partial/corrupt upload **fails loudly** with a FATAL log (visible in the app's
24-h logs), never serves wrong weights.

## 4. GitHub environment (one time)

Repository **Settings → Environments → `cellgemma-serve`**:

| Kind | Name | Value | Status |
|---|---|---|---|
| Variable | `DOCKERHUB_USERNAME` | `mobasherbarsi` | ✅ set |
| Variable | `DOCKERHUB_IMAGE` | `cellgemma-serve` | ✅ set |
| Secret | `DOCKERHUB_TOKEN` | (Docker Hub access token, Read/Write) | ⚠️ **you must add** |
| Variable | `SERVE_APP_ID` | (from §2.4) | when the app exists |
| Secret | `SERVE_EMAIL` | (your Serve login) | optional (manual fallback works) |
| Secret | `SERVE_PASSWORD` | (your Serve password) | optional (manual fallback works) |

**Docker Hub token (the one thing to add):** https://hub.docker.com/settings/security →
*New Access Token* → name it e.g. `cellgemma-serve-ci` (Read/Write) → paste the value
into the GitHub environment secret `DOCKERHUB_TOKEN`. (Your account password also works
— the workflow resolves a JWT for it — but a token is safer.)

Why Docker Hub (and why the pipeline is belt-and-braces): Serve pulls images
**without credentials**, so the repository must be public and the image anonymously
pullable. The workflow therefore (a) **creates** `mobasherbarsi/cellgemma-serve` as
public if it does not exist yet, (b) forces `private:false` on it, (c) pushes only
after the 12-check smoke passes, and (d) verifies Serve's exact fetch path — anonymous
registry token + manifest lookup, must be HTTP 200 — and **fails the run** otherwise.
Tag cleanup keeps only the newest tag.

## 5. First deploy

1. Merge to `main` → `deploy-serve-image.yml` runs: build → **12-check smoke on the real
   image** → push `ghcr.io/crispr-fun/cellgemma-serve:<YYYYMMDD-HHMMSS-sha7>` →
   Playwright updates the Serve form → health-polls
   `https://cellgemma.serve.scilifelab.se/healthz` (30-min budget: includes the
   3–5 min model cold start).
2. If `SERVE_EMAIL/PASSWORD/APP_ID` are not set yet, the workflow prints manual
   instructions instead — paste the printed image ref into the Serve form, click Update.
3. **First-deploy checklist** (record results in OPS.md release log):
   - [ ] `/healthz` → `{"status":"ok"}`
   - [ ] browser: reference example (Panobinostat/A549) runs; top genes match the
         published reference (sampling varies; compare the HDAC-response cluster)
   - [ ] downloaded JSON provenance shows model revision `6212145…`, engine, precision
   - [ ] submit a 6-row example screen → cancel → **Resume** → completes; summary.csv downloads
   - [ ] upload a small `.h5ad` (≤90 MB) control profile → predict against it
   - [ ] performance memo filled in PERF.md (tok/s, Quick/Research wall times, peak RSS)
   - [ ] set visibility **Public**; record the DOI

## 6. Rollback

1. `workflow_dispatch` the deploy workflow with `image_tag` = previous tag
   (digests are printed in the publish job log and kept in OPS.md), **or** paste the old
   ref into the Serve form manually.
2. Weights and job data live on the volume → rollbacks keep all runtime data; the model
   cold start applies again (~3–5 min).

## 7. Troubleshooting catalog

| Symptom | First check |
|---|---|
| App never healthy, engine.log: `No config.json` | weights not uploaded / wrong path — File Manager contents |
| engine.log: manifest MISMATCH | partial upload — re-upload the zip (resumable) |
| engine.log: OOM / killed during load | precision too high for the tier → set `CELLGEMMA_PRECISION=int4` in the form's env? (Serve injects none) → rebuild image with `ENV CELLGEMMA_PRECISION=int4`, or request more RAM |
| Healthy but predictions 502 | model server died mid-run — engine.log; usually memory → lower precision |
| 413 on h5ad upload | expected under the 100 MB ingress cap until the 2 GB raise is approved |
| Token count ≠ 4,128 in the smoke test | tokenizer/revision drift — re-upload weights from the pinned revision; CI's real-assets job guards the prompt side |
| Login-wall false "healthy" | the deployer uses `redirect:manual` + JSON assert for exactly this; verify manually if you see it |
| Serve can't pull the image | tag must exist publicly + be `linux/amd64`; `docker buildx imagetools inspect <ref>` |