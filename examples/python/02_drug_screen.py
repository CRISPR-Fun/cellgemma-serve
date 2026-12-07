#!/usr/bin/env python3
"""A small resumable drug screen with the Python toolkit.

Run from the repository root after ./setup.sh::

    .venv/bin/python examples/python/02_drug_screen.py            # first 4 drugs
    .venv/bin/python examples/python/02_drug_screen.py --drugs 14 # the whole example panel

Results are written after every drug. If the run is interrupted (the laptop sleeps, you
press Ctrl-C), run the same command again: finished drugs are skipped.
"""

import argparse
import csv
import os
from pathlib import Path

from cellgemma_kit import CellGemma, SamplingConfig, make_backend
from cellgemma_kit.screen import load_vectors, read_perturbation_csv, run_screen

ROOT = Path(__file__).resolve().parents[2]

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--csv", default=ROOT / "examples/screens/drug_screen_example.csv")
ap.add_argument("--drugs", type=int, default=4, help="How many rows of the CSV to run")
ap.add_argument("--replicates", type=int, default=3)
ap.add_argument("--max-new-tokens", type=int, default=512)
ap.add_argument("--readout", nargs="*", default=["CD274", "B2M"], help="Genes to score across the screen")
ap.add_argument("--out", default="results/drug_screen_example")
args = ap.parse_args()

cg = CellGemma(make_backend(os.environ.get("CELLGEMMA_BACKEND", "auto")))
if cg.backend.name == "mock":
    print("MOCK BACKEND: the output below is synthetic, not predictions.")
control = cg.control("tahoe", 0)
perturbations = [cg.from_spec(row) for row in read_perturbation_csv(args.csv)[: args.drugs]]
print(f"{len(perturbations)} drugs x {args.replicates} replicates x {args.max_new_tokens} tokens "
      f"on {control.decoder}:{control.cell_id}")

summary = run_screen(
    cg, perturbations, control, args.out,
    replicates=args.replicates,
    sampling=SamplingConfig(max_new_tokens=args.max_new_tokens, seed=2026),
    readout_genes=args.readout,
    chunk_size=1,  # checkpoint after every drug
    progress=lambda done, total: print(f"  {done}/{total} done", flush=True),
)

# Candidates are ranked by the first readout's z-score. Rows where no sample called the
# gene are marked baseline_only and left unranked: check call fractions before trusting a row.
gene = args.readout[0]
print(f"\nRanked by {gene} (see {summary}):")
with open(summary, newline="") as fh:
    for row in csv.DictReader(fh):
        print(f"  {row['id']:<24} z={row[f'{gene}_z'] or 'unranked':<9} residual={row[f'{gene}_mean_residual']:<9} "
              f"called up {row[f'{gene}_frac_up']}, down {row[f'{gene}_frac_down']}")

ids, genes, residual = load_vectors(args.out, field="mean_residual")
print(f"\nSaved drug-specific residuals for {len(ids)} drugs x {len(genes):,} genes in {args.out}/vectors")
