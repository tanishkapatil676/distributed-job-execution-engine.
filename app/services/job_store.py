from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.job import Job
from app.schemas.job import JobCreate, JobResponse, JobStatus

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "QUEUED": {"RUNNING", "CANCELLED"},
    "RUNNING": {"SUCCEEDED", "FAILED", "RETRYING"},
    "RETRYING": {"QUEUED", "FAILED", "CANCELLED"},
    "SUCCEEDED": set(),
    "FAILED": set(),
    "CANCELLED": set(),
}


def create_job(db: Session, request: JobCreate) -> JobResponse:
    job = Job(
        job_type=request.job_type,
        payload=request.payload,
        priority=request.priority,
        status="QUEUED",
    )

    try:
        db.add(job)
        db.commit()
        db.refresh(job)
        return JobResponse.model_validate(job)
    except Exception:
        db.rollback()
        raise


def get_job(db: Session, job_id: UUID) -> JobResponse | None:
    job = db.scalar(select(Job).where(Job.id == job_id))

    if job is None:
        return None

    return JobResponse.model_validate(job)


def update_job_status(
    db: Session,
    job_id: UUID,
    new_status: JobStatus,
) -> JobResponse | None:
    job = db.scalar(select(Job).where(Job.id == job_id))

    if job is None:
        return None

    allowed = ALLOWED_TRANSITIONS.get(job.status, set())

    if new_status not in allowed:
        raise ValueError(
            f"Cannot transition job from {job.status} to {new_status}."
        )

    try:
        job.status = new_status
        db.commit()
        db.refresh(job)
        return JobResponse.model_validate(job)
    except Exception:
        db.rollback()
        raise
