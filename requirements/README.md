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

# 3. pin for the target platform
uv pip compile /tmp/reqs-in.txt --python-platform x86_64-unknown-linux-gnu \
    -o requirements/linux-py312.txt
```

The Docker build installs with `--extra-index-url https://download.pytorch.org/whl/cpu`
so `torch==<ver>` resolves to the CPU wheel (no CUDA, ~200 MB instead of ~2.5 GB).