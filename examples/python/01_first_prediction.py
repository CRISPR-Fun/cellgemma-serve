#!/usr/bin/env python3
"""Two predictions with the Python toolkit: a drug and a CRISPR knockdown.

Run from the repository root after ./setup.sh::

    .venv/bin/python examples/python/01_first_prediction.py

If the web app is running (./start.sh) this uses the model it already holds in memory;
otherwise it loads the model into this process, which takes a few seconds and several GB.
Six samples of 512 tokens take a few minutes on most Macs.
"""

import json
import os
from pathlib import Path

from cellgemma_kit import CellGemma, make_backend

cg = CellGemma(make_backend(os.environ.get("CELLGEMMA_BACKEND", "auto")))
if cg.backend.name == "mock":
    print("MOCK BACKEND: the output below is synthetic, not predictions.")
print("Backend:", cg.backend.describe())

# 1. Google's reference example: the HDAC inhibitor Panobinostat on an A549 control cell.
control = cg.control("tahoe", cell_idx=0)             # one of 100 bundled A549 cells
drug = cg.drug("Panobinostat", "Cc1[nH]c2ccccc2c1CCNCc1ccc(/C=C/C(=O)NO)cc1", 0.5, unit="uM")
result = cg.predict(drug, control, replicates=3, max_new_tokens=512, seed=42)

print(f"\n{result.perturbation.label}: replicate overlap {result.replicate_overlap()}")
print(result.to_dataframe(top=10).to_string(index=False))
print("MDM2:", result.readout("MDM2"))

# 2. MYC knockdown in K562 cells (CRISPRi), following three erythroid and MYC-target genes.
k562 = cg.control("k562", cell_idx=0)
knockdown = cg.predict(cg.knockdown("MYC"), k562, replicates=3, max_new_tokens=512, seed=7)
print(f"\n{knockdown.perturbation.label}")
for gene in ("GYPB", "HBZ", "NPM1"):
    print(f"  {gene}: {knockdown.readout(gene)}")

# 3. Save everything, including the provenance record, next to this script's working directory.
out = Path("results")
out.mkdir(exist_ok=True)
for res in (result, knockdown):
    path = out / f"{res.perturbation.id}.json"
    path.write_text(json.dumps(res.to_dict(top=200, include_vectors=True), indent=1, default=str))
    print("wrote", path)
