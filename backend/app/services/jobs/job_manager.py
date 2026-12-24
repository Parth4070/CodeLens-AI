import threading
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from app.utils.logger import logger

# Job states
QUEUED = "queued"
RUNNING = "running"
COMPLETED = "completed"
FAILED = "failed"
ACTIVE_STATES = (QUEUED, RUNNING)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class Job:
    id: str
    repo_id: str
    repository: str
    status: str = QUEUED
    stage: str = QUEUED
    current: int = 0
    total: int = 0
    message: str = "Waiting to start"
    result: dict | None = None
    error: str | None = None
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["progress"] = round(self.current / self.total, 3) if self.total else None
        return data


# A job function receives a progress reporter: report(stage, current, total, message)
Reporter = Callable[[str, int, int, str], None]
JobFunction = Callable[[Reporter], dict]


class JobManager:
    """
    Minimal in-process job queue for long-running indexing work.

    Jobs run on a small thread pool; their state lives in memory, so it is
    lost on restart and not shared between multiple API processes. That's
    enough for a single-instance deployment; a multi-instance one would move
    this to a real queue (Redis/RQ, Celery, ...).
    """

    def __init__(self, max_workers: int = 1, max_jobs_kept: int = 100):
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="indexer")
        self._jobs: "OrderedDict[str, Job]" = OrderedDict()
        self._lock = threading.Lock()
        self._max_jobs_kept = max_jobs_kept

    def submit(self, repo_id: str, repository: str, fn: JobFunction) -> tuple[Job, bool]:
        """
        Queue `fn` for a repo. If a job for the same repo is already queued or
        running, that job is returned instead (second value False), so a
        double-click doesn't index the same repo twice in parallel.
        """
        with self._lock:
            for job in self._jobs.values():
                if job.repo_id == repo_id and job.status in ACTIVE_STATES:
                    return self._copy(job), False

            job = Job(id=uuid.uuid4().hex, repo_id=repo_id, repository=repository)
            self._jobs[job.id] = job
            self._prune()

        self._executor.submit(self._run, job.id, fn)
        return self._copy(job), True

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return self._copy(job) if job else None

    def list(self) -> list[Job]:
        with self._lock:
            return [self._copy(job) for job in reversed(self._jobs.values())]

    def shutdown(self):
        self._executor.shutdown(wait=False, cancel_futures=True)

    # internals

    def _run(self, job_id: str, fn: JobFunction):
        self._update(job_id, status=RUNNING, stage="starting", message="Starting")

        def report(stage: str, current: int = 0, total: int = 0, message: str = ""):
            self._update(job_id, stage=stage, current=current, total=total, message=message or stage)

        try:
            result = fn(report)
        except Exception as e:
            logger.exception(f"Job {job_id} failed: {e}")
            self._update(job_id, status=FAILED, stage=FAILED, error=str(e), message="Failed")
            return

        self._update(job_id, status=COMPLETED, stage=COMPLETED, result=result, message="Done")

    def _update(self, job_id: str, **changes: Any):
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            for key, value in changes.items():
                setattr(job, key, value)
            job.updated_at = _now()

    def _prune(self):
        # Drop the oldest finished jobs beyond the limit (never active ones).
        finished = [jid for jid, job in self._jobs.items() if job.status not in ACTIVE_STATES]
        while len(self._jobs) > self._max_jobs_kept and finished:
            self._jobs.pop(finished.pop(0), None)

    @staticmethod
    def _copy(job: Job) -> Job:
        return Job(**asdict(job))
