from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.models.worker import Worker


def submit_job(
    client: TestClient,
    job_type: str = "report.generate",
    payload: dict | None = None,
) -> dict:
    response = client.post(
        "/jobs",
        json={
            "job_type": job_type,
            "payload": payload or {},
        },
    )
    assert response.status_code == 201
    return response.json()


def test_list_jobs_and_pagination(client: TestClient) -> None:
    submit_job(client, "report.generate")
    submit_job(client, "data.process")
    submit_job(client, "report.generate")

    response = client.get("/jobs?skip=0&limit=2")

    assert response.status_code == 200
    data = response.json()
    assert len(data["items"]) == 2
    assert data["total"] == 3
    assert data["skip"] == 0
    assert data["limit"] == 2

    second_page = client.get("/jobs?skip=2&limit=2")
    assert second_page.status_code == 200
    assert len(second_page.json()["items"]) == 1


def test_filter_jobs_by_status(client: TestClient) -> None:
    job = submit_job(client)

    client.patch(
        f"/jobs/{job['id']}/status",
        json={"status": "RUNNING"},
    )

    response = client.get("/jobs?status=RUNNING")

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["id"] == job["id"]


def test_filter_jobs_by_type(client: TestClient) -> None:
    submit_job(client, "report.generate")
    submit_job(client, "data.process")

    response = client.get("/jobs?job_type=report.generate")

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["job_type"] == "report.generate"


def test_invalid_pagination_parameters(client: TestClient) -> None:
    assert client.get("/jobs?skip=-1").status_code == 422
    assert client.get("/jobs?limit=0").status_code == 422
    assert client.get("/jobs?limit=101").status_code == 422


def test_invalid_status_filter(client: TestClient) -> None:
    response = client.get("/jobs?status=UNKNOWN")
    assert response.status_code == 422


def test_cancel_queued_job(client: TestClient) -> None:
    job = submit_job(client)

    response = client.post(f"/jobs/{job['id']}/cancel")

    assert response.status_code == 200
    assert response.json()["status"] == "CANCELLED"

    retrieved = client.get(f"/jobs/{job['id']}")
    assert retrieved.json()["status"] == "CANCELLED"


def test_cannot_cancel_running_job(client: TestClient) -> None:
    job = submit_job(client)

    client.patch(
        f"/jobs/{job['id']}/status",
        json={"status": "RUNNING"},
    )

    response = client.post(f"/jobs/{job['id']}/cancel")

    assert response.status_code == 409


def test_cancel_missing_job(client: TestClient) -> None:
    response = client.post(f"/jobs/{uuid4()}/cancel")
    assert response.status_code == 404


def test_idempotency_same_key_same_request(client: TestClient) -> None:
    headers = {"Idempotency-Key": "phase3-test-key-001"}
    payload = {
        "job_type": "report.generate",
        "payload": {"source": "sales.csv"},
    }

    first = client.post("/jobs", json=payload, headers=headers)
    second = client.post("/jobs", json=payload, headers=headers)

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] == second.json()["id"]

    listing = client.get("/jobs")
    assert listing.json()["total"] == 1


def test_idempotency_same_key_different_request(client: TestClient) -> None:
    headers = {"Idempotency-Key": "phase3-test-key-002"}

    first = client.post(
        "/jobs",
        json={"job_type": "report.generate", "payload": {"a": 1}},
        headers=headers,
    )

    second = client.post(
        "/jobs",
        json={"job_type": "data.process", "payload": {"a": 2}},
        headers=headers,
    )

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["detail"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"


def test_idempotency_key_length_validation(client: TestClient) -> None:
    response = client.post(
        "/jobs",
        json={"job_type": "report.generate", "payload": {}},
        headers={"Idempotency-Key": "x" * 256},
    )
    assert response.status_code == 422


def test_worker_listing(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as db:
        db.add(
            Worker(
                name="worker-test-01",
                hostname="worker-host-01",
                status="ACTIVE",
                worker_metadata={"version": "1.0"},
            )
        )
        db.commit()

    response = client.get("/workers")

    assert response.status_code == 200
    workers = response.json()
    assert len(workers) == 1
    assert workers[0]["name"] == "worker-test-01"
    assert workers[0]["hostname"] == "worker-host-01"
    assert workers[0]["status"] == "ACTIVE"


def test_swagger_and_openapi_documentation(client: TestClient) -> None:
    docs = client.get("/docs")
    schema = client.get("/openapi.json")

    assert docs.status_code == 200
    assert schema.status_code == 200

    paths = schema.json()["paths"]

    assert "/jobs" in paths
    assert "/jobs/{job_id}" in paths
    assert "/jobs/{job_id}/cancel" in paths
    assert "/workers" in paths
    assert "/health" in paths
