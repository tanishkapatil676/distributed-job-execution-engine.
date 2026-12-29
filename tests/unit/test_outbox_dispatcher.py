from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.outbox_event import OutboxEvent
from app.queue.dispatcher import (
    JOB_EVENTS_STREAM,
    dispatch_outbox_batch,
)


class FakeRedis:
    def __init__(self, should_fail: bool = False) -> None:
        self.messages: list[tuple[str, dict[str, str]]] = []
        self.should_fail = should_fail

    def xadd(
        self,
        stream: str,
        fields: dict[str, str],
    ) -> str:
        if self.should_fail:
            raise RuntimeError("Simulated Redis publishing failure.")

        self.messages.append((stream, fields))
        return f"test-{len(self.messages)}-0"


def create_outbox_event(session_factory) -> str:
    with session_factory() as db:
        event = OutboxEvent(
            aggregate_type="JOB",
            aggregate_id=uuid4(),
            event_type="JOB_CREATED",
            payload={
                "job_id": "test-job-101",
                "to_status": "QUEUED",
            },
        )
        db.add(event)
        db.flush()
        event_id = str(event.id)
        db.commit()

    return event_id


def test_dispatch_publishes_outbox_event(session_factory) -> None:
    event_id = create_outbox_event(session_factory)
    fake_redis = FakeRedis()

    with session_factory() as db:
        count = dispatch_outbox_batch(db, fake_redis)

    assert count == 1
    assert len(fake_redis.messages) == 1

    stream, fields = fake_redis.messages[0]

    assert stream == JOB_EVENTS_STREAM
    assert fields["outbox_event_id"] == event_id
    assert fields["event_type"] == "JOB_CREATED"

    with session_factory() as db:
        event = db.scalar(
            select(OutboxEvent).where(OutboxEvent.id == event_id)
        )

        assert event is not None
        assert event.published_at is not None
        assert event.publish_attempts == 1


def test_dispatch_does_not_mark_event_on_redis_failure(
    session_factory,
) -> None:
    event_id = create_outbox_event(session_factory)
    fake_redis = FakeRedis(should_fail=True)

    with session_factory() as db, pytest.raises(RuntimeError, match="Simulated Redis"):
        dispatch_outbox_batch(db, fake_redis)

    with session_factory() as db:
        event = db.scalar(
            select(OutboxEvent).where(OutboxEvent.id == event_id)
        )

        assert event is not None
        assert event.published_at is None
        assert event.publish_attempts == 1


def test_dispatch_skips_already_published_events(
    session_factory,
) -> None:
    create_outbox_event(session_factory)
    fake_redis = FakeRedis()

    with session_factory() as db:
        first_count = dispatch_outbox_batch(db, fake_redis)

    with session_factory() as db:
        second_count = dispatch_outbox_batch(db, fake_redis)

    assert first_count == 1
    assert second_count == 0
    assert len(fake_redis.messages) == 1


def test_dispatch_retries_failed_event_successfully(session_factory) -> None:
    event_id = create_outbox_event(session_factory)
    fake_redis = FakeRedis(should_fail=True)

    with session_factory() as db, pytest.raises(RuntimeError):
        dispatch_outbox_batch(db, fake_redis)

    with session_factory() as db:
        event = db.scalar(
            select(OutboxEvent).where(OutboxEvent.id == event_id)
        )
        assert event is not None
        assert event.published_at is None
        assert event.publish_attempts == 1

    fake_redis.should_fail = False

    with session_factory() as db:
        count = dispatch_outbox_batch(db, fake_redis)

    assert count == 1
    assert len(fake_redis.messages) == 1

    with session_factory() as db:
        event = db.scalar(
            select(OutboxEvent).where(OutboxEvent.id == event_id)
        )
        assert event is not None
        assert event.published_at is not None
        assert event.publish_attempts == 2
