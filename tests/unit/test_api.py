from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_root_endpoint() -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_health_endpoint() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_submit_job() -> None:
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


def test_get_job() -> None:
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


def test_invalid_job_request() -> None:
    response = client.post(
        "/jobs",
        json={
            "job_type": "report.generate",
            "payload": {"source": "sales.csv"},
            "priority": 99,
        },
    )

    assert response.status_code == 422


def test_missing_job() -> None:
    response = client.get(f"/jobs/{uuid4()}")

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "JOB_NOT_FOUND"