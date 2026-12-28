import os
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.db.session import get_db
from app.main import app

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")

if not TEST_DATABASE_URL:
    raise RuntimeError("TEST_DATABASE_URL must be configured before running tests.")

test_engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)

TestSessionLocal = sessionmaker(
    bind=test_engine,
    autoflush=False,
    expire_on_commit=False,
)


def override_get_db() -> Generator[Session, None, None]:
    db = TestSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(autouse=True)
def clean_test_database() -> Generator[None, None, None]:
    with test_engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE TABLE outbox_events, job_events, "
                "job_attempts, jobs, workers CASCADE"
            )
        )
    yield


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def session_factory() -> sessionmaker[Session]:
    return TestSessionLocal


@pytest.fixture(scope="session", autouse=True)
def dispose_test_engine() -> Generator[None, None, None]:
    yield
    test_engine.dispose()
