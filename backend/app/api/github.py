from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.dependencies import (
    get_clone_service,
    get_indexing_service,
    get_job_manager,
    get_repository_service,
)
from app.services.github.clone_service import CloneService
from app.services.github.repo_url import RepoRef, parse_repo_url
from app.services.github.repository_service import RepositoryService
from app.services.indexing.indexing_service import IndexingService
from app.services.jobs.job_manager import JobManager, Reporter
from app.utils.logger import logger

router = APIRouter(
    prefix="/github",
    tags=["GitHub"]
)

# Cap how many skipped files are echoed back in a job result.
MAX_SKIPPED_IN_RESPONSE = 50


class CloneRepositoryRequest(BaseModel):
    repo_url: str


def run_indexing_job(
    repo: RepoRef,
    clone_service: CloneService,
    indexing_service: IndexingService,
    report: Reporter,
) -> dict:
    """The body of an indexing job; runs on a JobManager worker thread."""
    report("cloning", 0, 0, f"Cloning {repo.full_name}")
    cloned = clone_service.clone_repository(repo)

    def progress(stage: str, current: int, total: int):
        label = {
            "parsing": "Parsing files",
            "embedding": "Embedding chunks",
            "storing": "Storing vectors",
        }.get(stage, stage)
        report(stage, current, total, f"{label} ({current}/{total})" if total else label)

    result = indexing_service.index_repository(
        cloned.path,
        repo.repo_id,
        repo_metadata={
            "repo_host": repo.host,
            "repo_owner": repo.owner,
            "repo_name": repo.name,
            "commit_sha": cloned.commit_sha,
        },
        progress=progress,
    )

    return {
        "repository": repo.full_name,
        "repo_id": repo.repo_id,
        "commit_sha": cloned.commit_sha,
        "document_count": len(result.documents),
        "files_indexed": result.files_indexed,
        "skipped_count": len(result.skipped_files),
        "skipped_files": result.skipped_files[:MAX_SKIPPED_IN_RESPONSE],
    }


@router.post("/clone", status_code=202)
def clone_repository(
    request: CloneRepositoryRequest,
    clone_service: CloneService = Depends(get_clone_service),
    indexing_service: IndexingService = Depends(get_indexing_service),
    jobs: JobManager = Depends(get_job_manager),
):
    """
    Validate the URL, then clone + index in the background.
    Returns a job; poll GET /jobs/{job_id} for progress and the result.
    """
    try:
        repo = parse_repo_url(request.repo_url)
    except ValueError as e:
        logger.warning(f"Rejected repository URL: {e}")
        raise HTTPException(status_code=400, detail=str(e)) from e

    job, created = jobs.submit(
        repo_id=repo.repo_id,
        repository=repo.full_name,
        fn=lambda report: run_indexing_job(repo, clone_service, indexing_service, report),
    )

    return {
        "job_id": job.id,
        "repo_id": repo.repo_id,
        "repository": repo.full_name,
        "status": job.status,
        "already_running": not created,
    }


# Plain `def` (not `async def`): filesystem work is blocking, and FastAPI
# runs sync endpoints in a threadpool instead of the event loop.
@router.get("/scan/{repo_id}")
def scan_repository(
    repo_id: str,
    clone_service: CloneService = Depends(get_clone_service),
    repository_service: RepositoryService = Depends(get_repository_service),
):
    try:
        repository_path = clone_service.repo_path(repo_id)
        files = repository_service.get_source_files(repository_path)

        return {
            "repo_id": repo_id,
            "file_count": len(files),
            "files": [
                file.relative_to(repository_path).as_posix()
                for file in files
            ],
        }

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Repository not found") from None
    except Exception as e:
        logger.exception(f"Unexpected error in scan_repository: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e
