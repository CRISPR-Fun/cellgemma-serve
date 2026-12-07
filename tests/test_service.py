"""API tests for the CellGemma web app in mock mode (no model, no network)."""

import importlib
import io
import json
import time
import zipfile

import httpx

import numpy as np
import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture
def client(store, tmp_path, monkeypatch):
    monkeypatch.setenv("CELLGEMMA_BACKEND", "mock")
    monkeypatch.setenv("CELLGEMMA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("CELLGEMMA_JOB_CHUNK_SIZE", "4")
    monkeypatch.setenv("CELLGEMMA_MAX_SYNC_TOKENS", "2048")
    import service.app.config as config

    importlib.reload(config)
    import service.app.jobs as jobs
    import service.app.main as main

    importlib.reload(jobs)
    importlib.reload(main)
    main.store = store
    with TestClient(main.app, base_url="http://127.0.0.1:18792") as c:
        yield c


def test_info_and_decoders(client):
    info = client.get("/v1/info").json()
    assert info["mock_mode"] is True and "Research use only" in info["disclaimer"]
    assert any(d["name"] == "k562" for d in client.get("/v1/decoders").json())


def test_uploaded_control_decoder_must_match_if_explicit(client, store, monkeypatch):
    # Use the same synthetic assets for both names to exercise a non-default profile.
    decoder = store.decoder("tahoe")
    monkeypatch.setattr(store, "decoder", lambda _: decoder)
    profile = {"decoder": "k562", "expression": {"GENE001": 1.5}}
    cid = client.post("/v1/controls", json=profile).json()["control_id"]
    pert = {"type": "raw", "text": "test"}
    ref = {"control_id": cid, "decoder": "tahoe"}
    sample = {"replicates": 1, "max_new_tokens": 32}
    assert client.post("/v1/prompt", params=ref, json=pert).status_code == 400
    assert client.post("/v1/predict", json={"control": ref, "perturbation": pert}).status_code == 400
    assert client.post("/v1/jobs", json={"control": ref, "perturbations": [pert]}).status_code == 400
    csv = {"file": ("test.csv", b"type,text\nraw,test\n")}
    assert client.post("/v1/jobs/csv", data=ref, files=csv).status_code == 400
    assert client.get("/v1/jobs").json() == []
    del ref["decoder"]
    assert client.post("/v1/prompt", params=ref, json=pert).json()["decoder"] == "k562"
    pred = client.post("/v1/predict", json={"control": ref, "perturbation": pert, "sampling": sample,
                                          "readout_genes": ["GENE002"]}).json()
    assert pred["decoder"] == "k562"
    assert pred["readouts"]["GENE002"]["baseline_only"] is True
    assert pred["readouts"]["GENE002"]["mean_residual"] == 0
    for req in (client.post("/v1/jobs", json={"control": ref, "perturbations": [pert], "sampling": sample}),
                client.post("/v1/jobs/csv", data={**ref, **sample}, files=csv)):
        assert req.status_code == 202
        job = client.get(req.json()["status_url"]).json()
        assert job["params"]["control"]["decoder"] == "k562"


@pytest.mark.parametrize("failure", ["timeout", "disconnect", 502, 504, 429])
def test_model_server_posts_are_never_repeated(monkeypatch, failure):
    from service.app.config import Settings
    from service.app.inference import backend_for

    backend = backend_for(Settings(backend="openai-server"))
    attempts = []

    def accept(*args, **kwargs):
        attempts.append(kwargs["json"])
        if failure == "timeout":
            raise httpx.ReadTimeout("late")
        if failure == "disconnect":
            raise httpx.RemoteProtocolError("lost response")
        return httpx.Response(failure)

    monkeypatch.setattr(backend._client, "post", accept)
    try:
        with pytest.raises(RuntimeError):
            backend._post("/chat/completions", {})
        assert len(attempts) == 1
    finally:
        backend.close()


@pytest.mark.parametrize("headers", [
    {"Host": "cellgemma.example.org"},                # DNS rebinding: another name for this Mac
    {"Origin": "https://attacker.example.org"},       # a page on another site calling the app
])
def test_only_local_requests_are_answered(client, headers):
    assert client.get("/v1/info").status_code == 200
    assert client.get("/v1/info", headers={"Origin": "http://127.0.0.1:18792"}).status_code == 200
    assert client.get("/v1/info", headers={"Host": "localhost:18792"}).status_code == 200
    # The Serve public URL (any subdomain of the platform) is accepted too.
    assert client.get("/v1/info", headers={"Host": "cellgemma.serve.scilifelab.se"}).status_code == 200
    assert client.get("/v1/info", headers={"Origin": "https://cellgemma.serve.scilifelab.se"}).status_code == 200
    assert client.get("/v1/info", headers=headers).status_code == 403
    assert client.post("/v1/jobs/csv", files={"file": ("s.csv", b"type,text\nraw,x\n")}, headers=headers).status_code == 403
    assert client.get("/v1/jobs").json() == []


def test_vector_archive_is_incremental_and_readable(tmp_path):
    from service.app.main import _stream_vectors

    payload = b"x" * (1024 * 1024)
    (tmp_path / "a.npz").write_bytes(payload)
    (tmp_path / "b.npz").write_bytes(b"second")
    blocks = list(_stream_vectors(tmp_path))
    assert max(map(len, blocks)) < 300 * 1024
    with zipfile.ZipFile(io.BytesIO(b"".join(blocks))) as archive:
        assert archive.read("vectors/a.npz") == payload
        assert archive.read("vectors/b.npz") == b"second"


def test_predict_and_limits(client):
    body = {"perturbation": {"type": "knockdown", "genes": ["GENE003"]},
            "control": {"decoder": "tahoe", "bundled_cell": 0},
            "sampling": {"replicates": 2, "max_new_tokens": 64, "seed": 1},
            "readout_genes": ["GENE010", "NOPE"]}
    r = client.post("/v1/predict", json=body)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["n_replicates"] == 2 and data["top_genes"]
    assert data["readouts"]["NOPE"] is None
    body["sampling"]["replicates"] = 50
    assert client.post("/v1/predict", json=body).status_code == 422


def test_prompt_endpoint(client):
    r = client.post("/v1/prompt", json={"type": "drug", "name": "X", "smiles": "CC", "concentration": 1})
    assert r.status_code == 200
    assert r.json()["wrapped_prompt"].startswith("<bos><|turn>user\n")


def test_single_sample_has_no_variance_estimate(client):
    r = client.post("/v1/predict", json={
        "perturbation": {"type": "knockdown", "genes": ["GENE003"]},
        "sampling": {"replicates": 1, "max_new_tokens": 64},
        "readout_genes": ["GENE010"], "include_vectors": True,
    })
    assert r.status_code == 200, r.text
    data = r.json()
    assert all(g["sd_lfc"] is None for g in data["top_genes"])
    assert data["readouts"]["GENE010"]["sd_lfc"] is None
    assert data["readouts"]["GENE010"]["t"] is None
    assert data["sd_lfc"] == [None] * len(data["genes"])
    assert len(data["mean_residual"]) == len(data["genes"])


def test_model_server_samples_run_one_at_a_time(client, monkeypatch):
    from cellgemma_kit.backends import OpenAIServerBackend
    from service.app.config import settings

    calls = []

    def reply(self, path, body):
        calls.append(body)
        return {"choices": [{"index": 0, "message": {"content": "+GENE003 -GENE010"}, "finish_reason": "stop"}],
                "usage": {"completion_tokens": 4}}

    monkeypatch.setattr(OpenAIServerBackend, "_post", reply)
    monkeypatch.setattr(settings, "backend", "openai-server")
    monkeypatch.setattr(settings, "max_sync_tokens", 8192)
    assert client.get("/v1/info").json()["backend"] == "openai-server"
    body = {"perturbation": {"type": "knockdown", "genes": ["GENE003"]},
            "sampling": {"replicates": 3, "max_new_tokens": 8192, "seed": 0}}
    r = client.post("/v1/predict", json=body)
    assert r.status_code == 200, r.text
    assert [c["seed"] for c in calls] == [0, 1, 2]
    assert all(c["max_tokens"] == 8192 and c["stop"] == ["<turn|>"] and c["top_k"] == 64 for c in calls)
    assert all(len(c["messages"]) == 1 and "n" not in c for c in calls)
    assert [p["seed"] for p in r.json()["replicates"]] == [0, 1, 2]
    assert [p["completion_tokens"] for p in r.json()["replicates"]] == [4, 4, 4]
    assert all(g["sd_lfc"] == 0 for g in r.json()["top_genes"])
    assert r.json()["provenance"]["backend"]["backend"] == "openai-server"
    calls.clear()
    body["sampling"]["seed"] = None
    assert client.post("/v1/predict", json=body).status_code == 200
    assert all("seed" not in c for c in calls)
    monkeypatch.setattr(settings, "max_sync_tokens", 2048)
    assert client.post("/v1/predict", json=body).status_code == 422


def test_control_upload_use_and_delete(client, store):
    profile = {"decoder": "tahoe", "cell_id": "mine", "expression": {"GENE001": 1.5, "GENE002": 0.2}}
    r = client.post("/v1/controls", json=profile)
    assert r.status_code == 201, r.text
    cid = r.json()["control_id"]
    assert [c["control_id"] for c in client.get("/v1/controls").json()] == [cid]
    body = {"perturbation": {"type": "knockdown", "genes": "GENE001"},
            "control": {"decoder": "tahoe", "control_id": cid},
            "sampling": {"replicates": 1, "max_new_tokens": 32}}
    assert client.post("/v1/predict", json=body).json()["control_id"] == "mine"
    assert client.delete(f"/v1/controls/{cid}").status_code == 204
    assert client.get("/v1/controls").json() == []
    assert client.post("/v1/predict", json=body).status_code == 400
    assert client.delete("/v1/controls/ctl_missing").status_code == 404


def test_h5ad_upload(client, tmp_path, store):
    ad = pytest.importorskip("anndata")
    import pandas as pd

    rng = np.random.default_rng(0)
    obs = pd.DataFrame({"treatment": ["DMSO"] * 30 + ["drug"] * 30}, index=[f"c{i}" for i in range(60)])
    adata = ad.AnnData(X=rng.poisson(1.5, (60, 200)).astype(np.float32), obs=obs,
                       var=pd.DataFrame(index=store.genes))
    path = tmp_path / "x.h5ad"
    adata.write_h5ad(path)
    r = client.post("/v1/controls/h5ad", files={"file": ("x.h5ad", path.read_bytes())},
                    data={"decoder": "tahoe", "control_key": "treatment", "control_values": "DMSO"})
    assert r.status_code == 201, r.text
    meta = r.json()["profiles"][0]["metadata"]
    assert meta["n_cells"] == 30 and meta["decoder_gene_coverage"] == 1.0


def test_job_lifecycle(client):
    csv_text = "id,type,genes\n" + "\n".join(f"kd{i},knockdown,GENE{i:03d}" for i in range(6))
    r = client.post("/v1/jobs/csv", files={"file": ("s.csv", io.BytesIO(csv_text.encode()))},
                    data={"name": "t", "replicates": "2", "max_new_tokens": "64", "readout_genes": "GENE100"})
    assert r.status_code == 202, r.text
    job_id = r.json()["id"]
    for _ in range(100):
        job = client.get(f"/v1/jobs/{job_id}").json()
        if job["status"] in ("completed", "failed"):
            break
        time.sleep(0.05)
    assert job["status"] == "completed", job
    assert job["n_done"] == 6
    summary = client.get(f"/v1/jobs/{job_id}/summary").json()
    assert summary["n_rows"] == 6 and "GENE100_z" in summary["rows"][0]
    assert client.get(f"/v1/jobs/{job_id}/files/summary.csv").status_code == 200
    assert client.get(f"/v1/jobs/{job_id}/files/vectors.zip").status_code == 200
    assert client.get(f"/v1/jobs/{job_id}/files/..%2Fjobs.sqlite3").status_code == 404
    assert client.get("/v1/jobs/job_missing").status_code == 404
    provenance = client.get(f"/v1/jobs/{job_id}/files/provenance.json").json()
    assert provenance["service_job_id"] == job_id


def test_job_validation(client):
    bad = {"perturbations": [{"type": "knockdown", "genes": "GENE001"}], "readout_genes": ["NOTAGENE"]}
    assert client.post("/v1/jobs", json=bad).status_code == 400
    dup = {"perturbations": [{"type": "knockdown", "genes": "GENE001"}] * 2}
    assert client.post("/v1/jobs", json=dup).status_code == 400


def test_screen_seeds_across_chunks(client, monkeypatch):
    from cellgemma_kit.backends import OpenAIServerBackend
    from service.app.config import settings

    def reply(self, path, body):
        return {"choices": [{"message": {"content": "+GENE003 -GENE010"}}]}

    monkeypatch.setattr(OpenAIServerBackend, "_post", reply)
    monkeypatch.setattr(settings, "backend", "openai-server")
    monkeypatch.setattr(settings, "job_chunk_size", 2)
    r = client.post("/v1/jobs", json={
        "perturbations": [{"type": "knockdown", "genes": [f"GENE00{i}"]} for i in range(3)],
        "sampling": {"replicates": 2, "seed": 5},
    })
    assert r.status_code == 202, r.text
    url = f"/v1/jobs/{r.json()['id']}"
    for _ in range(100):
        job = client.get(url).json()
        if job["status"] in ("completed", "failed"):
            break
        time.sleep(0.05)
    assert job["status"] == "completed", job
    lines = client.get(f"{url}/files/replicates.jsonl").text.splitlines()
    assert [json.loads(line)["seed"] for line in lines] == [5, 6, 1005, 1006, 2005, 2006]


def test_cancel_then_resume_before_dequeue(store, tmp_path, monkeypatch):
    import asyncio
    from service.app.jobs import JobManager

    async def exercise():
        jobs = JobManager(store, tmp_path)
        calls = []
        monkeypatch.setattr(jobs, "_run", lambda jid: calls.append(jid))
        jid = jobs.submit("test", {}, 1)
        assert jobs.cancel(jid)
        assert jid not in jobs._payloads
        assert jobs.resume(jid)
        jobs.start()
        await jobs._queue.join()
        await jobs.stop()
        assert calls == [jid]
        assert not jobs._payloads

    asyncio.run(exercise())


def test_jobs_interrupted_by_a_restart_can_be_resumed(store, tmp_path):
    import asyncio
    from service.app.jobs import JobManager

    async def exercise():
        first = JobManager(store, tmp_path)
        jid = first.submit("test", {}, 1)
        assert first.get(jid)["status"] == "queued"
        second = JobManager(store, tmp_path)  # the app was stopped and started again
        assert second.get(jid)["status"] == "interrupted"
        assert second.active_count() == 0
        assert second.resume(jid) and second.get(jid)["status"] == "queued"

    asyncio.run(exercise())


def test_upload_restrictions(client, monkeypatch):
    from service.app.config import settings
    monkeypatch.setattr(settings, "max_upload_mb", 0)
    assert client.post("/v1/controls/h5ad", files={"file": ("test.h5ad", b"invalid")},
                       data={"decoder": "tahoe"}).status_code == 403
    assert client.post("/v1/jobs/csv", files={"file": ("s.csv", b"\xff")}).status_code == 400
    monkeypatch.setattr(settings, "max_job_perturbations", 1)
    assert client.post("/v1/jobs/csv", files={"file": ("s.csv", b"id\na\nb")}).status_code == 422
