# Performance
**Status: P0 spike in progress (2026-12-07) — measured numbers fill in below**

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

## Measured: engine load (target: 12 vCPU x86, the Serve tier)

| Precision | Load time (NAS read → ready) | Peak RSS | Notes |
|---|---|---|---|
| _pending_ | | | |

## Measured: generation (reference example, 1 sample)

| Mode | Tokens | Wall time | tok/s (decode) |
|---|---|---|---|
| _pending_ Quick (256) | | | |
| _pending_ Research (1024) | | | |

## Measured: quality vs the published reference (Panobinostat/A549, seed 42)

| Precision | Signed-gene fraction | Top-40 overlap (up+down) vs MLX-8-bit reference | Verdict |
|---|---|---|---|
| _pending int8_ | | | |
| _pending bf16_ | | | |

## User-facing SLA (fill after P0/P2, then state in the UI help tab)

- Quick prediction (1 sample, 256 tokens): target **≤ 2 min** on 12 vCPU
- Research (3 × 1024, seed 42): target **≤ 15 min**, runs as a queued job with live progress
- Cold start after redeploy/restart: ~3–5 min (NAS read + engine load)

## Method (P0 spike)

1. `python -m model_server --model-dir models/cellgemma-e4b --precision {int8,bf16}` in a
   12-vCPU container (local Docker mirrors the target class for load/RSS; x86 tok/s
   measured on the target tier itself in P2, or a KTH node).
2. `scripts/smoke_test.py` against each mode (4,128-token gate, signed-gene fraction).
3. `resource.getrusage` / `ps -o rss` for peak; engine.log for tok/s per generation.
4. Kill criteria (from PLAN.md §5.2): int8 peak > 18 GB or signed-gene fraction < 90%
   → bf16/24 GB becomes the default; both fail → llama.cpp/GPU fallback path.