"""Service settings, all from environment variables.

Locally the app talks to ``model_server`` over loopback and keeps jobs and control
profiles in ``./data``. In the deployed container ``start-script.sh`` exports the final
values (Serve gives the container no way to inject env vars): the model server URL, the
data directory on the mounted project volume, and the public host names the app answers to.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from cellgemma_kit.paths import LOCAL_SERVER_URL

def _int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


def _bool(name: str, default: bool) -> bool:
    value = os.environ.get(name, str(default)).strip().lower()
    if value not in {"1", "true", "yes", "on", "0", "false", "no", "off"}:
        raise ValueError(f"Invalid boolean for {name}")
    return value in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    # openai-server: the model_server process started alongside the app. mock: fake output
    # for tests and CI.
    backend: str = field(default_factory=lambda: os.environ.get("CELLGEMMA_BACKEND", "openai-server"))
    server_url: str = field(default_factory=lambda: os.environ.get("CELLGEMMA_SERVER_URL", LOCAL_SERVER_URL))
    server_timeout_s: float = field(default_factory=lambda: float(os.environ.get("CELLGEMMA_SERVER_TIMEOUT_S", 3600)))

    data_dir: Path = field(default_factory=lambda: Path(os.environ.get("CELLGEMMA_DATA_DIR", "data")))
    # Host names the app answers to. The app has no login (public apps on Serve get no SSO in
    # front), so it refuses requests addressed to any other host name (DNS rebinding) or
    # made from another site's page. Exact hosts plus host *suffixes*: the Serve subdomain is
    # chosen at deploy time and Serve cannot inject env vars, so any *.serve.scilifelab.se
    # host is accepted by default.
    allowed_hosts: tuple[str, ...] = field(default_factory=lambda: tuple(
        h.strip() for h in os.environ.get("CELLGEMMA_ALLOWED_HOSTS", "127.0.0.1,localhost,::1").split(",") if h.strip()))
    allowed_host_suffixes: tuple[str, ...] = field(default_factory=lambda: tuple(
        s.strip() for s in os.environ.get("CELLGEMMA_ALLOWED_HOST_SUFFIXES", ".serve.scilifelab.se").split(",") if s.strip()))

    # Limits. The engine generates one sample at a time, so these mostly bound how long a run takes.
    max_sync_replicates: int = field(default_factory=lambda: _int("CELLGEMMA_MAX_SYNC_REPLICATES", 5))
    max_sync_tokens: int = field(default_factory=lambda: _int("CELLGEMMA_MAX_SYNC_TOKENS", 8192))
    max_job_perturbations: int = field(default_factory=lambda: _int("CELLGEMMA_MAX_JOB_PERTURBATIONS", 5000))
    max_job_replicates: int = field(default_factory=lambda: _int("CELLGEMMA_MAX_JOB_REPLICATES", 20))
    max_active_jobs: int = field(default_factory=lambda: _int("CELLGEMMA_MAX_ACTIVE_JOBS", 5))
    job_chunk_size: int = field(default_factory=lambda: _int("CELLGEMMA_JOB_CHUNK_SIZE", 1))
    # 90 MB stays under the Serve ingress body limit (100 MB); request a higher limit for
    # large .h5ad uploads (docs/DEPLOY.md).
    max_upload_mb: int = field(default_factory=lambda: _int("CELLGEMMA_MAX_UPLOAD_MB", 90))
    preload_assets: bool = field(default_factory=lambda: _bool("CELLGEMMA_PRELOAD_ASSETS", True))

    @property
    def mock(self) -> bool:
        return self.backend == "mock"

    def ensure_dirs(self) -> None:
        if self.backend not in {"mock", "openai-server"}:
            raise ValueError("CELLGEMMA_BACKEND must be openai-server or mock.")
        for sub in ("jobs", "controls", "uploads"):
            (self.data_dir / sub).mkdir(parents=True, exist_ok=True)


settings = Settings()
