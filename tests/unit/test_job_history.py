from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.models.job_attempt import JobAttempt
from app.models.job_event import JobEvent
from app.models.outbox_event import OutboxEvent
from app.services.job_store import (
    finish_job_attempt,
    get_job_attempts,
    start_job_attempt,
)


def test_job_history_and_retry_lifecycle(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    created = client.post(
        "/jobs",
        json={
            "job_type": "report.generate",
            "payload": {"source": "sales.csv"},
        },
    )

    assert created.status_code == 201
    job_id = UUID(created.json()["id"])

    with session_factory() as db:
        # First execution attempt.
        start_job_attempt(db, job_id)

        attempts = get_job_attempts(db, job_id)
        assert len(attempts) == 1
        first_attempt_id = attempts[0].id

        # First attempt fails, so the job enters RETRYING.
        failed_job = finish_job_attempt(
            db,
            job_id,
            first_attempt_id,
            success=False,
            error_message="Temporary processing error",
        )

        assert failed_job.status == "RETRYING"

        # Second execution attempt.
        start_job_attempt(db, job_id)

        attempts = get_job_attempts(db, job_id)
        assert len(attempts) == 2
        second_attempt_id = attempts[1].id

        # Second attempt succeeds.
        completed_job = finish_job_attempt(
            db,
            job_id,
            second_attempt_id,
            success=True,
            result={"report": "generated"},
        )

        assert completed_job.status == "SUCCEEDED"

    # Verify the public history endpoints.
    events_response = client.get(f"/jobs/{job_id}/events")
    attempts_response = client.get(f"/jobs/{job_id}/attempts")

    assert events_response.status_code == 200
    assert attempts_response.status_code == 200

    events = events_response.json()
    attempts = attempts_response.json()

    assert len(attempts) == 2
    assert attempts[0]["status"] == "FAILED"
    assert attempts[1]["status"] == "SUCCEEDED"
    assert attempts[1]["result"] == {"report": "generated"}

    event_types = [event["event_type"] for event in events]

    assert "JOB_CREATED" in event_types
    assert "JOB_ATTEMPT_STARTED" in event_types
    assert "JOB_ATTEMPT_FAILED" in event_types
    assert "JOB_ATTEMPT_SUCCEEDED" in event_types

    # Verify transactional outbox records were persisted.
    with session_factory() as db:
        event_count = db.scalar(
            select(func.count()).select_from(JobEvent)
        )
        outbox_count = db.scalar(
            select(func.count()).select_from(OutboxEvent)
        )
        attempt_count = db.scalar(
            select(func.count()).select_from(JobAttempt)
        )

        assert event_count == 5
        assert outbox_count == 5
        assert attempt_count == 2


def test_history_endpoints_return_404_for_missing_job(
    client: TestClient,
) -> None:
    missing_id = UUID(
        "00000000-0000-0000-0000-000000000001"
    )

    assert client.get(f"/jobs/{missing_id}/events").status_code == 404
    assert client.get(f"/jobs/{missing_id}/attempts").status_code == 404
