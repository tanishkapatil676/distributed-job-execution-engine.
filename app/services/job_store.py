from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.job import Job
from app.models.job_attempt import JobAttempt
from app.models.job_event import JobEvent
from app.models.outbox_event import OutboxEvent
from app.schemas.job import JobCreate, JobResponse, JobStatus

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "QUEUED": {"RUNNING", "CANCELLED"},
    "RUNNING": {"SUCCEEDED", "FAILED", "RETRYING"},
    "RETRYING": {"QUEUED", "FAILED", "CANCELLED"},
    "SUCCEEDED": set(),
    "FAILED": set(),
    "CANCELLED": set(),
}


def _record_event(
    db: Session,
    job: Job,
    event_type: str,
    from_status: str | None,
    to_status: str,
    details: dict[str, Any] | None = None,
) -> None:
    event_details = details or {}

    db.add(
        JobEvent(
            job_id=job.id,
            event_type=event_type,
            from_status=from_status,
            to_status=to_status,
            details=event_details,
        )
    )

    db.add(
        OutboxEvent(
            aggregate_type="JOB",
            aggregate_id=job.id,
            event_type=event_type,
            payload={
                "job_id": str(job.id),
                "event_type": event_type,
                "from_status": from_status,
                "to_status": to_status,
                "details": event_details,
            },
        )
    )


def create_job(db: Session, request: JobCreate) -> JobResponse:
    job = Job(
        job_type=request.job_type,
        payload=request.payload,
        priority=request.priority,
        status="QUEUED",
    )

    try:
        db.add(job)
        db.flush()

        _record_event(
            db,
            job,
            "JOB_CREATED",
            None,
            "QUEUED",
            {"job_type": job.job_type},
        )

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
    try:
        job = db.scalar(
            select(Job).where(Job.id == job_id).with_for_update()
        )

        if job is None:
            return None

        old_status = job.status
        allowed = ALLOWED_TRANSITIONS.get(old_status, set())

        if new_status not in allowed:
            raise ValueError(
                f"Cannot transition job from {old_status} to {new_status}."
            )

        job.status = new_status

        _record_event(
            db,
            job,
            "JOB_STATUS_CHANGED",
            old_status,
            new_status,
        )

        db.commit()
        db.refresh(job)
        return JobResponse.model_validate(job)
    except Exception:
        db.rollback()
        raise


def start_job_attempt(
    db: Session,
    job_id: UUID,
    worker_id: UUID | None = None,
) -> JobResponse:
    try:
        job = db.scalar(
            select(Job).where(Job.id == job_id).with_for_update()
        )

        if job is None:
            raise ValueError("Job not found.")

        if job.status not in {"QUEUED", "RETRYING"}:
            raise ValueError(f"Cannot start an attempt for a {job.status} job.")

        if job.attempt_count >= job.max_attempts:
            raise ValueError("Job has reached its maximum number of attempts.")

        old_status = job.status
        job.attempt_count += 1
        job.status = "RUNNING"

        attempt = JobAttempt(
            job_id=job.id,
            worker_id=worker_id,
            attempt_number=job.attempt_count,
            status="RUNNING",
        )
        db.add(attempt)
        db.flush()

        _record_event(
            db,
            job,
            "JOB_ATTEMPT_STARTED",
            old_status,
            "RUNNING",
            {
                "attempt_id": str(attempt.id),
                "attempt_number": attempt.attempt_number,
                "worker_id": str(worker_id) if worker_id else None,
            },
        )

        db.commit()
        db.refresh(job)
        return JobResponse.model_validate(job)
    except Exception:
        db.rollback()
        raise


def finish_job_attempt(
    db: Session,
    job_id: UUID,
    attempt_id: UUID,
    success: bool,
    result: dict[str, Any] | None = None,
    error_message: str | None = None,
) -> JobResponse:
    try:
        job = db.scalar(
            select(Job).where(Job.id == job_id).with_for_update()
        )

        if job is None:
            raise ValueError("Job not found.")

        attempt = db.scalar(
            select(JobAttempt)
            .where(
                JobAttempt.id == attempt_id,
                JobAttempt.job_id == job_id,
            )
            .with_for_update()
        )

        if attempt is None:
            raise ValueError("Job attempt not found.")

        if attempt.status != "RUNNING" or job.status != "RUNNING":
            raise ValueError("Only a running attempt can be completed.")

        old_status = job.status
        attempt.finished_at = datetime.now(UTC)

        if success:
            attempt.status = "SUCCEEDED"
            attempt.result = result
            job.status = "SUCCEEDED"
            event_type = "JOB_ATTEMPT_SUCCEEDED"
        else:
            attempt.status = "FAILED"
            attempt.error_message = error_message or "Job execution failed."

            if job.attempt_count < job.max_attempts:
                job.status = "RETRYING"
            else:
                job.status = "FAILED"

            event_type = "JOB_ATTEMPT_FAILED"

        _record_event(
            db,
            job,
            event_type,
            old_status,
            job.status,
            {
                "attempt_id": str(attempt.id),
                "attempt_number": attempt.attempt_number,
                "error_message": attempt.error_message,
            },
        )

        db.commit()
        db.refresh(job)
        return JobResponse.model_validate(job)
    except Exception:
        db.rollback()
        raise


def get_job_events(db: Session, job_id: UUID) -> list[JobEvent]:
    return list(
        db.scalars(
            select(JobEvent)
            .where(JobEvent.job_id == job_id)
            .order_by(JobEvent.created_at, JobEvent.id)
        ).all()
    )


def get_job_attempts(db: Session, job_id: UUID) -> list[JobAttempt]:
    return list(
        db.scalars(
            select(JobAttempt)
            .where(JobAttempt.job_id == job_id)
            .order_by(JobAttempt.attempt_number)
        ).all()
    )
