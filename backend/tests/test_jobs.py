import threading
import time

import pytest

from app.services.jobs.job_manager import COMPLETED, FAILED, JobManager


def wait_for(manager: JobManager, job_id: str, timeout: float = 5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = manager.get(job_id)
        if job.status in (COMPLETED, FAILED):
            return job
        time.sleep(0.01)
    raise AssertionError("job did not finish in time")


@pytest.fixture
def manager():
    m = JobManager(max_workers=2, max_jobs_kept=3)
    yield m
    m.shutdown()


def test_job_completes_with_result_and_progress(manager):
    def work(report):
        report("embedding", 5, 10, "Embedding chunks (5/10)")
        return {"ok": True}

    job, created = manager.submit("a__b", "a/b", work)
    assert created
    done = wait_for(manager, job.id)
    assert done.status == COMPLETED
    assert done.result == {"ok": True}
    # the last progress report survives completion
    assert done.to_dict()["progress"] == 0.5


def test_job_failure_is_captured(manager):
    def work(report):
        raise ValueError("Repository not found")

    job, _ = manager.submit("a__b", "a/b", work)
    done = wait_for(manager, job.id)
    assert done.status == FAILED
    assert done.error == "Repository not found"


def test_duplicate_active_job_is_reused(manager):
    release = threading.Event()

    def slow(report):
        release.wait(5)
        return {}

    first, created1 = manager.submit("a__b", "a/b", slow)
    second, created2 = manager.submit("a__b", "a/b", slow)
    other, created3 = manager.submit("c__d", "c/d", lambda r: {})
    assert created1 and not created2 and created3
    assert second.id == first.id
    assert other.id != first.id
    release.set()
    wait_for(manager, first.id)

    # once finished, the same repo can be indexed again
    _, created4 = manager.submit("a__b", "a/b", lambda r: {})
    assert created4


def test_unknown_job(manager):
    assert manager.get("nope") is None


def test_old_finished_jobs_are_pruned(manager):
    ids = []
    for i in range(5):
        job, _ = manager.submit(f"r{i}__x", f"r{i}/x", lambda r: {})
        wait_for(manager, job.id)
        ids.append(job.id)
    remaining = {j.id for j in manager.list()}
    assert len(remaining) <= 4
    assert ids[-1] in remaining
    assert ids[0] not in remaining


def test_get_returns_a_snapshot(manager):
    job, _ = manager.submit("a__b", "a/b", lambda r: {})
    snapshot = manager.get(job.id)
    snapshot.status = "tampered"
    assert manager.get(job.id).status != "tampered"
