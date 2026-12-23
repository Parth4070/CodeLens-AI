from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.services.github.clone_service import CloneService
from app.services.github.repo_url import parse_repo_url
from app.services.github.repository_service import RepositoryService
from app.services.indexing.indexing_service import IndexingService
from app.utils.logger import logger

router = APIRouter(
    prefix="/github",
    tags=["GitHub"]
)

_clone_service: CloneService | None = None
_repository_service: RepositoryService | None = None
_indexing_service: IndexingService | None = None

# Cap how many skipped files are echoed back in the response.
MAX_SKIPPED_IN_RESPONSE = 50


def get_clone_service() -> CloneService:
    global _clone_service
    if _clone_service is None:
        _clone_service = CloneService()
    return _clone_service


def get_repository_service() -> RepositoryService:
    global _repository_service
    if _repository_service is None:
        _repository_service = RepositoryService()
    return _repository_service


def get_indexing_service() -> IndexingService:
    global _indexing_service
    if _indexing_service is None:
        _indexing_service = IndexingService()
    return _indexing_service


class CloneRepositoryRequest(BaseModel):
    repo_url: str


# Plain `def` (not `async def`): cloning, embedding and Qdrant calls are
# blocking, and FastAPI runs sync endpoints in a threadpool instead of
# freezing the event loop for every other request.
@router.post("/clone")
def clone_repository(request: CloneRepositoryRequest):
    try:
        repo = parse_repo_url(request.repo_url)

        path = get_clone_service().clone_repository(repo)
        result = get_indexing_service().index_repository(path, repo.repo_id)

        return {
            "repository": repo.full_name,
            "repo_id": repo.repo_id,
            "path": str(path),
            "document_count": len(result.documents),
            "files_indexed": result.files_indexed,
            "skipped_count": len(result.skipped_files),
            "skipped_files": result.skipped_files[:MAX_SKIPPED_IN_RESPONSE],
            "status": "indexed",
        }

    except ValueError as e:
        logger.warning(f"Repository validation/clone issue: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception(f"Unexpected error in clone_repository: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/scan/{repo_id}")
def scan_repository(repo_id: str):
    try:
        repository_path = get_clone_service().repo_path(repo_id)
        files = get_repository_service().get_source_files(repository_path)

        return {
            "repo_id": repo_id,
            "file_count": len(files),
            "files": [
                file.relative_to(repository_path).as_posix()
                for file in files
            ],
        }

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Repository not found")
    except Exception as e:
        logger.exception(f"Unexpected error in scan_repository: {e}")
        raise HTTPException(status_code=500, detail=str(e))
