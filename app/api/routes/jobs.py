from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from app.schemas.job import JobCreate, JobResponse
from app.services.job_store import create_job, get_job

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.post(
    "",
    response_model=JobResponse,
    status_code=status.HTTP_201_CREATED,
)
def submit_job(request: JobCreate) -> JobResponse:
    return create_job(request)


@router.get("/{job_id}", response_model=JobResponse)
def read_job(job_id: UUID) -> JobResponse:
    job = get_job(job_id)

    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "JOB_NOT_FOUND",
                "message": f"Job '{job_id}' was not found.",
            },
        )

    return job