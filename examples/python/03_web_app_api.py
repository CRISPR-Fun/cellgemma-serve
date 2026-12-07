#!/usr/bin/env python3
"""Use the running CellGemma web app from Python over HTTP.

Start the app (./start.sh), then from the repository root::

    .venv/bin/python examples/python/03_web_app_api.py

Needs only ``httpx``, so it also works from any other Python environment on this Mac
(``pip install httpx``). No key or login: the app only answers requests made on this Mac.
"""

import os
import sys
import time
from pathlib import Path

import httpx

BASE = os.environ.get("CELLGEMMA_APP", "http://127.0.0.1:18792").rstrip("/")

with httpx.Client(base_url=BASE, timeout=3600) as client:
    try:
        info = client.get("/v1/info").json()
    except httpx.ConnectError:
        sys.exit(f"No CellGemma app at {BASE}. Start it with ./start.sh")
    print(f"Connected to {BASE}: {info['model']} ({info['mlx_model']})")

    # 1. One prediction: MYC knockdown in K562 (bundled control cell 0), 3 replicates.
    r = client.post("/v1/predict", json={
        "perturbation": {"type": "knockdown", "genes": ["MYC"]},
        "control": {"decoder": "k562", "bundled_cell": 0},
        "sampling": {"replicates": 3, "max_new_tokens": 512, "seed": 42},
        "readout_genes": ["GYPB", "NPM1"],
        "top": 20,
    })
    r.raise_for_status()
    result = r.json()
    print(f"{result['perturbation']['label']}: replicate overlap {result['replicate_overlap_top50']}")
    for row in result["top_genes"][:10]:
        print(f"  {row['direction']:>4} {row['gene']:<10} freq={row['frequency']:.2f} mean LFC={row['mean_lfc']:+.3f}")
    print("Readouts:", result["readouts"])

    # 2. A screen from a CSV file, run by the app as a background job.
    #    256 tokens per sample keeps this demo to a few minutes. Use 1,024 or more for real work.
    csv_path = Path(__file__).resolve().parents[1] / "screens" / "dose_response_example.csv"
    with open(csv_path, "rb") as fh:
        r = client.post("/v1/jobs/csv", files={"file": (csv_path.name, fh, "text/csv")},
                        data={"name": "example-dose-response", "decoder": "tahoe", "bundled_cell": "0",
                              "replicates": "3", "max_new_tokens": "256", "readout_genes": "MDM2", "seed": "1"})
    r.raise_for_status()
    job_id = r.json()["id"]
    print(f"\nSubmitted {job_id}")
    while True:
        job = client.get(f"/v1/jobs/{job_id}").json()
        print(f"  {job['status']}: {job['n_done']}/{job['n_total']}")
        if job["status"] not in ("queued", "running"):
            break
        time.sleep(30)
    if job["status"] == "completed":
        out = Path("results") / f"{job_id}_summary.csv"
        out.parent.mkdir(exist_ok=True)
        out.write_bytes(client.get(f"/v1/jobs/{job_id}/files/summary.csv").content)
        print(f"Saved {out}")
    else:
        print("Job ended:", job.get("error"))
