#!/usr/bin/env python3
"""Package a downloaded model snapshot for upload through the Serve File Manager.

The platform's documented pattern for large models is: upload via the File Manager,
extract on the project volume, mount into the app — never bake weights into the image.
This script makes that upload safe and resumable-friendly:

1. writes ``manifest.sha256`` (per-file digests) into the model folder — the container
   verifies it on every boot, so a partial or corrupted upload fails loudly instead of
   serving wrong weights;
2. zips the folder (safetensors are already compressed; the zip is essentially the same
   size and gives the File Manager one resumable object) for a ~15.6 GB upload.

From the repository root::

    .venv/bin/python scripts/download_model.py --local-dir models/cellgemma-e4b
    .venv/bin/python scripts/make_upload_bundle.py --model-dir models/cellgemma-e4b

Then on Serve: Project → File Manager → upload the zip → built-in terminal →
``unzip <zip> && chmod -R 775 models`` (see docs/DEPLOY.md).
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import zipfile
from pathlib import Path

CHUNK = 1024 * 1024


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while block := fh.read(CHUNK):
            h.update(block)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model-dir", required=True, type=Path)
    ap.add_argument("--out", type=Path, help="Zip destination (default: <model-dir>.zip next to the folder)")
    args = ap.parse_args()

    model_dir: Path = args.model_dir
    if not (model_dir / "config.json").is_file():
        ap.error(f"{model_dir} does not look like a CellGemma model folder (no config.json).")
    revision_file = model_dir / ".cellgemma_revision"
    revision = revision_file.read_text().strip() if revision_file.is_file() else "unknown-revision"
    out = args.out or model_dir.with_name(model_dir.name + f"-{revision[:7]}.zip")

    print(f"Writing manifest.sha256 for {model_dir} ...", flush=True)
    lines = []
    total = 0
    for path in sorted(p for p in model_dir.rglob("*") if p.is_file()):
        rel = path.relative_to(model_dir).as_posix()
        if rel == "manifest.sha256":
            continue
        digest = sha256(path)
        lines.append(f"{digest}  {rel}")
        total += path.stat().st_size
    (model_dir / "manifest.sha256").write_text("\n".join(lines) + "\n")
    print(f"  {len(lines)} files, {total / 1e9:.2f} GB")

    print(f"Zipping to {out} ...", flush=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED, allowZip64=True) as archive:
        for path in sorted(p for p in model_dir.rglob("*") if p.is_file()):
            archive.write(path, path.relative_to(model_dir).as_posix())
    print(f"Done: {out} ({out.stat().st_size / 1e9:.2f} GB, revision {revision}).")
    print("Upload this zip through Serve → File Manager, then unzip it on the project volume.")
    return 0


if __name__ == "__main__":
    sys.exit(main())