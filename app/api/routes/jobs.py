from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.job import (
    JobAttemptResponse,
    JobCreate,
    JobEventResponse,
    JobListResponse,
    JobResponse,
    JobStatusUpdate,
)
from app.services.job_store import (
    create_job,
    get_job,
    get_job_attempts,
    get_job_events,
    list_jobs,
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
    idempotency_key: str | None = Header(
        default=None,
        alias="Idempotency-Key",
        min_length=1,
        max_length=255,
    ),
    db: Session = Depends(get_db),
) -> JobResponse:
    try:
        return create_job(db, request, idempotency_key)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "IDEMPOTENCY_KEY_CONFLICT",
                "message": str(exc),
            },
        ) from exc


@router.get("", response_model=JobListResponse)
def read_jobs(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    job_status: str | None = Query(default=None, alias="status"),
    job_type: str | None = Query(default=None, min_length=1, max_length=100),
    db: Session = Depends(get_db),
) -> JobListResponse:
    if job_status is not None and job_status not in {
        "QUEUED", "RUNNING", "SUCCEEDED",
        "FAILED", "RETRYING", "CANCELLED",
    }:
        raise HTTPException(
            status_code=422,
            detail="Invalid job status filter.",
        )

    jobs, total = list_jobs(
        db,
        skip=skip,
        limit=limit,
        job_status=job_status,
        job_type=job_type,
    )

    return JobListResponse(
        items=jobs,
        total=total,
        skip=skip,
        limit=limit,
    )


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


@router.post("/{job_id}/cancel", response_model=JobResponse)
def cancel_job(
    job_id: UUID,
    db: Session = Depends(get_db),
) -> JobResponse:
    try:
        job = update_job_status(db, job_id, "CANCELLED")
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
