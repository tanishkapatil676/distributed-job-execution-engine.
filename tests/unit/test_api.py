from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.models.job import Job


def test_root_endpoint(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_submit_job(client: TestClient) -> None:
    response = client.post(
        "/jobs",
        json={
            "job_type": "report.generate",
            "payload": {"source": "sales.csv"},
            "priority": 7,
        },
    )

    assert response.status_code == 201
    data = response.json()
    assert data["job_type"] == "report.generate"
    assert data["priority"] == 7
    assert data["status"] == "QUEUED"
    assert "id" in data
    assert "created_at" in data


def test_get_job(client: TestClient) -> None:
    created = client.post(
        "/jobs",
        json={
            "job_type": "report.generate",
            "payload": {"source": "sales.csv"},
        },
    )

    job_id = created.json()["id"]
    response = client.get(f"/jobs/{job_id}")

    assert response.status_code == 200
    assert response.json()["id"] == job_id
    assert response.json()["status"] == "QUEUED"


def test_invalid_job_request(client: TestClient) -> None:
    response = client.post(
        "/jobs",
        json={
            "job_type": "report.generate",
            "payload": {"source": "sales.csv"},
            "priority": 99,
        },
    )

    assert response.status_code == 422


def test_missing_job(client: TestClient) -> None:
    response = client.get(f"/jobs/{uuid4()}")

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "JOB_NOT_FOUND"


def test_job_status_transition(client: TestClient) -> None:
    created = client.post(
        "/jobs",
        json={"job_type": "report.generate", "payload": {}},
    )
    job_id = created.json()["id"]

    running = client.patch(
        f"/jobs/{job_id}/status",
        json={"status": "RUNNING"},
    )
    assert running.status_code == 200
    assert running.json()["status"] == "RUNNING"

    completed = client.patch(
        f"/jobs/{job_id}/status",
        json={"status": "SUCCEEDED"},
    )
    assert completed.status_code == 200
    assert completed.json()["status"] == "SUCCEEDED"


def test_invalid_job_status_transition(client: TestClient) -> None:
    created = client.post(
        "/jobs",
        json={"job_type": "report.generate", "payload": {}},
    )
    job_id = created.json()["id"]

    response = client.patch(
        f"/jobs/{job_id}/status",
        json={"status": "SUCCEEDED"},
    )

    assert response.status_code == 409


def test_job_survives_session_restart(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    created = client.post(
        "/jobs",
        json={
            "job_type": "report.generate",
            "payload": {"source": "persistent.csv"},
        },
    )
    assert created.status_code == 201
    job_id = created.json()["id"]

    with session_factory() as first_session:
        first_job = first_session.scalar(
            select(Job).where(Job.id == job_id)
        )
        assert first_job is not None
        assert first_job.payload == {"source": "persistent.csv"}

    with session_factory() as second_session:
        recovered_job = second_session.scalar(
            select(Job).where(Job.id == job_id)
        )
        assert recovered_job is not None
        assert recovered_job.status == "QUEUED"
