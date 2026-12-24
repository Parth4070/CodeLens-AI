from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import get_job_manager
from app.services.jobs.job_manager import JobManager

router = APIRouter(prefix="/jobs", tags=["Jobs"])


@router.get("")
def list_jobs(jobs: JobManager = Depends(get_job_manager)):
    return [job.to_dict() for job in jobs.list()]


@router.get("/{job_id}")
def get_job(job_id: str, jobs: JobManager = Depends(get_job_manager)):
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job.to_dict()
