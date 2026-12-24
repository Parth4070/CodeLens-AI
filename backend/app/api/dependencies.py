"""
Process-wide service instances, created lazily on first use.

Endpoints receive them through FastAPI `Depends(...)`, so tests can swap
any of them with `app.dependency_overrides[get_x] = lambda: fake`.
"""
from functools import lru_cache

from app.config.settings import settings
from app.services.github.clone_service import CloneService
from app.services.github.repository_service import RepositoryService
from app.services.indexing.indexing_service import IndexingService
from app.services.jobs.job_manager import JobManager
from app.services.rag.rag_service import RAGService


@lru_cache
def get_clone_service() -> CloneService:
    return CloneService()


@lru_cache
def get_repository_service() -> RepositoryService:
    return RepositoryService()


@lru_cache
def get_indexing_service() -> IndexingService:
    return IndexingService()


@lru_cache
def get_rag_service() -> RAGService:
    return RAGService()


@lru_cache
def get_job_manager() -> JobManager:
    return JobManager(
        max_workers=settings.INDEX_WORKERS,
        max_jobs_kept=settings.MAX_JOBS_KEPT,
    )
