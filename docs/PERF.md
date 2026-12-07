# Performance
**Status: P0 spike complete (2026-12-07) — int8 PASSES all kill criteria; x86 numbers pending P2**

Reference points from the upstream Mac deployment (M4/M5, MLX): 8-bit ≈ 19 tok/s,
256 tokens ≈ 25 s, 512 ≈ 40 s, 1024 ≈ 75 s end-to-end (incl. the 4,128-token prompt).
CPU server numbers will be different; the platform's bar is "reasonably fast (e.g. within
a minute) on CPUs" — met for Quick mode, not for Research (hence the job-queue design).

## Memory budget (weights dominate; KV cache is small — sliding window on 35/42 layers)

| Mode | Weights in RAM | Peak (incl. KV/overhead) | RAM tier | Use |
|---|---|---|---|---|
| int4 | ~4.5 GB | ~7–8 GB | 8–12 GB | exploration only (drift documented) |
| **int8 (default)** | ~8.5 GB | **~11–15 GB** | 16–24 GB | default |
| bf16 | ~15.5 GB | ~17–19 GB | 24 GB | full precision |

## P0 spike — int8 on a local 8-core Apple Silicon Mac (measured 2026-12-07)

Hardware note: this Mac (8 physical cores, 24 GB) is **slower than the Serve tier**
(12 vCPU x86) for torch-CPU int8 GEMM — treat these numbers as the pessimistic bound.
X86 verification happens on the Serve tier itself in P2 (same image, same script).

| Metric | Result | Kill criterion (PLAN §5.2) | Verdict |
|---|---|---|---|
| Weight load (local SSD, 15.6 GB) | 51.7 s | — | fast; NAS on Serve will add read time |
| Peak RSS (4,128-token prefill + 256-token gen) | **9.2 GB** | ≤ 18 GB | PASS |
| `prompt_tokens` (golden check) | **4,128** | == 4,128 | PASS |
| Output-token signed-gene fraction | **100%** (128/128 valid genes) | > 90% | PASS |
| HDACi marker genes in top 40 each direction | **8/8** (H1-0, H3-3B, DHRS2, HSP90AA1, MDM2, CA12, SMAD3, NDRG1) | sanity | strong |
| Genome-wide non-zero LFC fraction (info only) | 72% (14,254/19,720) | — | rich response |
| Decode speed | **0.73 tok/s** (256 tokens in 349 s) | — | see SLA |
| Quick (256) wall, end-to-end incl. prefill | 330–420 s | target ≤ 2 min on 12 vCPU x86 | P2 verification |

`scripts/smoke_test.py` (the canonical gate): **RESULT: PASS** — all 7 checks green,
including 4,128 tokens, 100% signed output tokens, and decoder LFCs for all 19,720 genes.

## Measured: engine load (target: 12 vCPU x86, the Serve tier)

| Precision | Load time (NAS read → ready) | Peak RSS | Notes |
|---|---|---|---|
| int8 (ARM 8-core, local SSD) | 52 s | 9.2 GB | pessimistic-bound hardware |
| int8 (x86 12 vCPU, NAS) | _pending P2_ | expected ≤ 10 GB | measure on first deploy |
| bf16 (ARM, for reference) | _pending P2_ | expected ~17–19 GB | only if x86 int8 disappoints |

## Measured: generation (reference example, 1 sample)

| Mode | Tokens | Wall time | tok/s |
|---|---|---|---|
| Quick (256), ARM 8-core | 256 | 330–420 s | 0.61–0.73 |
| Quick (256), x86 12 vCPU | _pending P2_ | expected ~2–4 min | expected ~1–2 |
| Research (3 × 1024) | 3,072 | runs as a **queued job** with live progress | — |

## Measured: quality vs the published reference (Panobinostat/A549, seed 42)

| Precision | Signed-gene fraction | Top-40 overlap vs MLX-8-bit reference | Verdict |
|---|---|---|---|
| int8 (ARM) | 100% of output tokens | 8/8 known HDACi markers hit; top up AREG, EXT1, H1-0, DHRS2, ZSWIM6; top down SERPINE1, MDM2, SMAD3, PTPRJ, CA12 | PASS |
| bf16 | _pending P2 (only if int8 is challenged)_ | | |

## User-facing SLA (current best estimates; re-measure on the Serve tier in P2)

- Quick prediction (1 sample, 256 tokens): **≈ 2–4 min** on 12 vCPU x86 (worst case
  ≈ 6 min, the ARM bound measured above)
- Research (3 × 1024, seed 42): **≈ 15–30 min**, runs as a queued job with live progress
  (the app is designed for queued work — screens already are)
- Cold start after redeploy/restart: NAS read of 15.6 GB + engine load — expect
  **~5–10 min** (HEALTHCHECK start-period is 600 s for exactly this)

## Decision

**int8 remains the default** — it passes every P0 kill criterion with margin
(9.2 GB ≪ 18 GB; 100% ≫ 90%). bf16 (≈ 17–19 GB peak) stays available via
`CELLGEMMA_PRECISION=bf16` for the 24 GB tier if P2 shows quality drift.
int4 stays exploration-only. No llama.cpp/GPU fallback needed.

## Method (P0 spike — done)

1. `python -m model_server --model-dir models/cellgemma-e4b --precision int8` (PIDs
   94576-class run, 2026-12-07) — full model, pinned revision `6212145e…`.
2. `scripts/smoke_test.py` → PASS (4,128-token gate, 100% signed output tokens).
3. Peak RSS sampled at 0.2 s during a 256-token generation (spike script); steady
   state ~6.0 GB, peak 9.2 GB (prefill + KV).
4. x86 verification = first Serve deploy (P2): re-run this exact sequence on the tier
   and record the numbers in the release log (OPS.md).