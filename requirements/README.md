# Image requirements

`linux-py312.txt` is the **fully pinned** dependency set for the Serve image
(x86_64 linux, Python 3.12, core + engine extras). It is what `Dockerfile.serve`
installs; `uv.lock` remains the source of truth for local development.

Regenerate after any dependency change in `pyproject.toml`:

```bash
# 1. refresh the lock
uv lock

# 2. collect the input list (core deps + engine extra)
python3 - <<'EOF'
import tomllib
d = tomllib.load(open("pyproject.toml", "rb"))
open("/tmp/reqs-in.txt", "w").write("\n".join(
    d["project"]["dependencies"] + d["project"]["optional-dependencies"]["engine"]))
EOF

# 3. pin for the target platform, WITH the PyTorch CPU index in the resolver:
uv pip compile /tmp/reqs-in.txt --python-platform x86_64-unknown-linux-gnu \
    --extra-index-url https://download.pytorch.org/whl/cpu \
    --index-strategy unsafe-best-match \
    -o requirements/linux-py312.txt
```

**Why the CPU index must be in the resolver:** without it, `uv pip compile` resolves
`torch` from PyPI's CUDA build and pins its ~16 `nvidia-*` dependencies + `triton`
(≈ 4.3 GB of GPU libraries) into the image. With the CPU index present, the
`torch==<ver>+cpu` local-version wheel sorts higher and wins, so the file pins
`torch==<ver>+cpu` and no CUDA dependencies at all. Verify after regenerating:

```bash
grep -E '^torch|^nvidia|^triton' requirements/linux-py312.txt
# expect:  torch==<ver>+cpu   and nothing else
```

`scripts/docker_smoke.sh` enforces the outcome: the built image must stay under
4 GB, so a regression back to CUDA wheels fails the CI gate.