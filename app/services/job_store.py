from datetime import UTC, datetime
from uuid import UUID, uuid4

from app.schemas.job import JobCreate, JobResponse

_JOBS: dict[UUID, JobResponse] = {}


def create_job(request: JobCreate) -> JobResponse:
    job = JobResponse(
        id=uuid4(),
        job_type=request.job_type,
        payload=request.payload,
        priority=request.priority,
        status="QUEUED",
        created_at=datetime.now(UTC),
    )

    _JOBS[job.id] = job
    return job


def get_job(job_id: UUID) -> JobResponse | None:
    return _JOBS.get(job_id)