import json
import shutil
import time

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import (
    get_clone_service,
    get_indexing_service,
    get_job_manager,
    get_rag_service,
)
from app.main import app
from app.services.github.clone_service import ClonedRepo
from app.services.jobs.job_manager import JobManager
from tests.conftest import make_sample_repo


class FakeCloneService:
    """'Clones' by copying the sample repo into the workspace."""

    def __init__(self, workspace, fail_with: str | None = None):
        self.workspace = workspace
        self.fail_with = fail_with

    def clone_repository(self, repo):
        if self.fail_with:
            raise ValueError(self.fail_with)
        source = make_sample_repo(self.workspace / "_template")
        dest = self.workspace / repo.repo_id
        shutil.copytree(source, dest)
        shutil.rmtree(source)
        return ClonedRepo(path=dest, commit_sha="deadbeef")

    def repo_path(self, repo_id):
        from app.services.github.clone_service import CloneService
        return CloneService(workspace=self.workspace).repo_path(repo_id)


@pytest.fixture
def jobs():
    manager = JobManager(max_workers=1)
    yield manager
    manager.shutdown()


@pytest.fixture
def clone_service(tmp_path):
    return FakeCloneService(tmp_path / "workspace")


@pytest.fixture
def client(rag_service, indexing_service, jobs, clone_service):
    app.dependency_overrides.update({
        get_rag_service: lambda: rag_service,
        get_indexing_service: lambda: indexing_service,
        get_job_manager: lambda: jobs,
        get_clone_service: lambda: clone_service,
    })
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def wait_for_job(client, job_id, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/jobs/{job_id}").json()
        if job["status"] in ("completed", "failed"):
            return job
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def index_demo(client):
    resp = client.post("/github/clone", json={"repo_url": "https://github.com/acme/demo"})
    assert resp.status_code == 202
    return wait_for_job(client, resp.json()["job_id"])


def test_health(client):
    assert client.get("/health").json() == {"status": "healthy"}


class TestCloneJobs:
    def test_clone_returns_job_and_completes(self, client):
        resp = client.post("/github/clone", json={"repo_url": "https://github.com/acme/demo"})
        assert resp.status_code == 202
        body = resp.json()
        assert body["repo_id"] == "acme__demo"
        assert body["repository"] == "acme/demo"
        assert body["status"] in ("queued", "running", "completed")

        job = wait_for_job(client, body["job_id"])
        assert job["status"] == "completed", job
        result = job["result"]
        assert result["repo_id"] == "acme__demo"
        assert result["commit_sha"] == "deadbeef"
        assert result["files_indexed"] == 4
        assert result["document_count"] > 0
        assert job["progress"] == 1.0

    def test_bad_url_rejected_immediately(self, client):
        resp = client.post("/github/clone", json={"repo_url": "file:///etc"})
        assert resp.status_code == 400

    def test_clone_failure_reported_on_job(self, client, clone_service):
        clone_service.fail_with = "Repository not found: 'acme/demo'"
        job = index_demo(client)
        assert job["status"] == "failed"
        assert "Repository not found" in job["error"]

    def test_unknown_job_404(self, client):
        assert client.get("/jobs/does-not-exist").status_code == 404

    def test_list_jobs(self, client):
        index_demo(client)
        listed = client.get("/jobs").json()
        assert listed and listed[0]["repo_id"] == "acme__demo"


class TestScan:
    def test_scan_after_index(self, client):
        index_demo(client)
        resp = client.get("/github/scan/acme__demo")
        assert resp.status_code == 200
        assert "pkg/billing.py" in resp.json()["files"]

    def test_scan_rejects_bad_ids(self, client):
        assert client.get("/github/scan/..").status_code in (400, 404)
        assert client.get("/github/scan/not-an-id").status_code == 400

    def test_scan_missing_repo(self, client):
        assert client.get("/github/scan/nobody__nothing").status_code == 404


class TestAsk:
    def test_ask(self, client):
        index_demo(client)
        resp = client.post("/rag/ask", json={"repo_id": "acme__demo", "question": "how is the sha256 hash computed?"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["answer"] == "stub answer"
        assert body["sources"][0]["url"].startswith("https://github.com/acme/demo/blob/deadbeef/pkg/billing.py#L")

    def test_ask_with_history(self, client, stub_llm):
        index_demo(client)
        stub_llm.rewrite = "How is the sha256 hash computed in calculate_hash?"
        resp = client.post("/rag/ask", json={
            "repo_id": "acme__demo",
            "question": "how is it computed?",
            "history": [
                {"role": "user", "content": "what does calculate_hash do?"},
                {"role": "assistant", "content": "It hashes data."},
            ],
        })
        assert resp.status_code == 200
        assert resp.json()["standalone_question"] == "How is the sha256 hash computed in calculate_hash?"

    @pytest.mark.parametrize("payload", [
        {"repo_id": "acme__demo", "question": ""},
        {"repo_id": "acme__demo", "question": "q", "top_k": 0},
        {"repo_id": "acme__demo", "question": "q", "history": [{"role": "system", "content": "x"}]},
        {"question": "q"},
    ])
    def test_validation(self, client, payload):
        assert client.post("/rag/ask", json=payload).status_code == 422

    def test_stream(self, client):
        index_demo(client)
        with client.stream("POST", "/rag/ask/stream", json={"repo_id": "acme__demo", "question": "sha256 hash"}) as resp:
            assert resp.status_code == 200
            assert resp.headers["content-type"].startswith("application/x-ndjson")
            events = [json.loads(line) for line in resp.iter_lines() if line]

        assert events[0]["type"] == "meta"
        assert events[0]["sources"]
        assert events[-1] == {"type": "done"}
        assert "".join(e["content"] for e in events if e["type"] == "token").strip() == "stub answer"

    def test_stream_llm_error_mid_stream(self, client, stub_llm):
        index_demo(client)

        def broken_stream(messages):
            yield "partial "
            raise RuntimeError("LLM went away")

        stub_llm.stream = broken_stream
        with client.stream("POST", "/rag/ask/stream", json={"repo_id": "acme__demo", "question": "hash"}) as resp:
            events = [json.loads(line) for line in resp.iter_lines() if line]
        assert events[-1] == {"type": "error", "detail": "LLM went away"}
