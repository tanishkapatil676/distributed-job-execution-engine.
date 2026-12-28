from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.job import (
    JobAttemptResponse,
    JobCreate,
    JobEventResponse,
    JobResponse,
    JobStatusUpdate,
)
from app.services.job_store import (
    create_job,
    get_job,
    get_job_attempts,
    get_job_events,
    update_job_status,
)

router = APIRouter(prefix="/jobs", tags=["jobs"])


def job_not_found(job_id: UUID) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={
            "code": "JOB_NOT_FOUND",
            "message": f"Job '{job_id}' was not found.",
        },
    )


@router.post(
    "",
    response_model=JobResponse,
    status_code=status.HTTP_201_CREATED,
)
def submit_job(
    request: JobCreate,
    db: Session = Depends(get_db),
) -> JobResponse:
    return create_job(db, request)


@router.get("/{job_id}", response_model=JobResponse)
def read_job(
    job_id: UUID,
    db: Session = Depends(get_db),
) -> JobResponse:
    job = get_job(db, job_id)

    if job is None:
        raise job_not_found(job_id)

    return job


@router.patch("/{job_id}/status", response_model=JobResponse)
def change_job_status(
    job_id: UUID,
    request: JobStatusUpdate,
    db: Session = Depends(get_db),
) -> JobResponse:
    try:
        job = update_job_status(db, job_id, request.status)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    if job is None:
        raise job_not_found(job_id)

    return job


@router.get("/{job_id}/events", response_model=list[JobEventResponse])
def read_job_events(
    job_id: UUID,
    db: Session = Depends(get_db),
) -> list[JobEventResponse]:
    if get_job(db, job_id) is None:
        raise job_not_found(job_id)

    events = get_job_events(db, job_id)

    return [
        JobEventResponse.model_validate(event)
        for event in events
    ]


@router.get("/{job_id}/attempts", response_model=list[JobAttemptResponse])
def read_job_attempts(
    job_id: UUID,
    db: Session = Depends(get_db),
) -> list[JobAttemptResponse]:
    if get_job(db, job_id) is None:
        raise job_not_found(job_id)

    attempts = get_job_attempts(db, job_id)

    return [
        JobAttemptResponse.model_validate(attempt)
        for attempt in attempts
    ]
