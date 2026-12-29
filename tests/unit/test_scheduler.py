import json
from uuid import uuid4

import pytest

from app.models.job import Job
from app.queue.scheduler import (
    READY_JOB_DATA,
    READY_QUEUE_PREFIX,
    READY_SEQUENCE,
    SCHEDULE_JOB_SCRIPT,
    schedule_job_event,
)


class FakeRedis:
    def __init__(self) -> None:
        self.acknowledged: list[str] = []
        self.scheduled: list[tuple] = []

    def eval(self, script, numkeys, *args):
        self.scheduled.append((script, numkeys, *args))
        return 1

    def xack(self, stream, group, message_id):
        self.acknowledged.append(message_id)
        return 1


def test_schedule_queued_job_in_priority_queue(session_factory) -> None:
    job_id = uuid4()

    with session_factory() as db:
        db.add(
            Job(
                id=job_id,
                job_type="EMAIL",
                payload={"to": "test@example.com"},
                priority=7,
                status="QUEUED",
                max_attempts=3,
                attempt_count=0,
            )
        )
        db.commit()

    fake_redis = FakeRedis()

    fields = {
        "event_type": "JOB_CREATED",
        "payload": json.dumps({"job_id": str(job_id)}),
    }

    with session_factory() as db:
        result = schedule_job_event(
            db, fake_redis, "1000-0", fields
        )

    assert result is True
    assert len(fake_redis.scheduled) == 1
    assert fake_redis.acknowledged == ["1000-0"]

    script, numkeys, *args = fake_redis.scheduled[0]

    assert script == SCHEDULE_JOB_SCRIPT
    assert numkeys == 4
    assert args[0] == f"job:scheduled:{job_id}"
    assert args[1] == READY_SEQUENCE
    assert args[2] == f"{READY_QUEUE_PREFIX}7"
    assert args[3] == READY_JOB_DATA
    assert args[4] == str(job_id)

    stored_data = json.loads(args[5])

    assert stored_data == {
        "job_id": str(job_id),
        "job_type": "EMAIL",
        "priority": 7,
        "payload": {"to": "test@example.com"},
    }


def test_cancelled_job_is_not_scheduled(session_factory) -> None:
    job_id = uuid4()

    with session_factory() as db:
        db.add(
            Job(
                id=job_id,
                job_type="EMAIL",
                payload={"to": "test@example.com"},
                priority=5,
                status="CANCELLED",
                max_attempts=3,
                attempt_count=0,
            )
        )
        db.commit()

    fake_redis = FakeRedis()

    fields = {
        "event_type": "JOB_CREATED",
        "payload": json.dumps({"job_id": str(job_id)}),
    }

    with session_factory() as db:
        result = schedule_job_event(
            db, fake_redis, "1001-0", fields
        )

    assert result is False
    assert fake_redis.scheduled == []
    assert fake_redis.acknowledged == ["1001-0"]


def test_missing_job_is_not_scheduled(session_factory) -> None:
    fake_redis = FakeRedis()

    fields = {
        "event_type": "JOB_CREATED",
        "payload": json.dumps({"job_id": str(uuid4())}),
    }

    with session_factory() as db:
        result = schedule_job_event(
            db, fake_redis, "1002-0", fields
        )

    assert result is False
    assert fake_redis.scheduled == []
    assert fake_redis.acknowledged == ["1002-0"]


def test_non_creation_event_is_acknowledged(session_factory) -> None:
    fake_redis = FakeRedis()

    fields = {
        "event_type": "JOB_STATUS_CHANGED",
        "payload": json.dumps({"job_id": str(uuid4())}),
    }

    with session_factory() as db:
        result = schedule_job_event(
            db, fake_redis, "1003-0", fields
        )

    assert result is False
    assert fake_redis.scheduled == []
    assert fake_redis.acknowledged == ["1003-0"]


class RecoveryFakeRedis(FakeRedis):
    def xgroup_create(self, *args, **kwargs):
        return True

    def __init__(self, entries):
        super().__init__()
        self.entries = entries
        self.claim_calls = []

    def xautoclaim(
        self,
        stream,
        group,
        consumer,
        min_idle_time,
        start,
        count,
    ):
        self.claim_calls.append(
            (stream, group, consumer, min_idle_time, start, count)
        )
        return "0-0", self.entries, []


def test_recover_pending_job_events(session_factory) -> None:
    from app.queue.scheduler import (
        JOB_EVENTS_STREAM,
        READY_QUEUE_PREFIX,
        SCHEDULER_GROUP,
        recover_pending_job_events,
    )

    job_id = uuid4()

    with session_factory() as db:
        db.add(
            Job(
                id=job_id,
                job_type="EMAIL",
                payload={"to": "recovery@example.com"},
                priority=9,
                status="QUEUED",
                max_attempts=3,
                attempt_count=0,
            )
        )
        db.commit()

    message_id = "2000-0"
    fields = {
        "event_type": "JOB_CREATED",
        "payload": json.dumps({"job_id": str(job_id)}),
    }

    fake_redis = RecoveryFakeRedis([(message_id, fields)])

    with session_factory() as db:
        recovered = recover_pending_job_events(
            db,
            fake_redis,
            "recovery-worker",
            min_idle_time_ms=30000,
            batch_size=5,
        )

    assert recovered == 1
    assert fake_redis.acknowledged == [message_id]
    assert len(fake_redis.scheduled) == 1

    assert fake_redis.claim_calls == [
        (
            JOB_EVENTS_STREAM,
            SCHEDULER_GROUP,
            "recovery-worker",
            30000,
            "0-0",
            5,
        )
    ]

    assert fake_redis.scheduled[0][4] == f"{READY_QUEUE_PREFIX}9"


def test_recovery_rejects_invalid_settings(session_factory) -> None:
    from app.queue.scheduler import recover_pending_job_events

    fake_redis = FakeRedis()

    with session_factory() as db, pytest.raises(ValueError):
        recover_pending_job_events(
            db, fake_redis, "worker-1", min_idle_time_ms=-1
        )

    with session_factory() as db, pytest.raises(ValueError):
        recover_pending_job_events(
            db, fake_redis, "worker-1", batch_size=0
        )
