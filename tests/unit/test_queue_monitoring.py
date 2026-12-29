from uuid import uuid4

from app.models.outbox_event import OutboxEvent
from app.queue.monitoring import get_queue_metrics


class FakeRedis:
    def __init__(self) -> None:
        self.queues = {
            1: 2,
            5: 3,
            10: 1,
        }

    def zcard(self, key: str) -> int:
        priority = int(key.rsplit(":", 1)[1])
        return self.queues.get(priority, 0)

    def xlen(self, stream: str) -> int:
        return 8


def test_get_queue_metrics(session_factory) -> None:
    with session_factory() as db:
        db.add_all(
            [
                OutboxEvent(
                    aggregate_type="JOB",
                    aggregate_id=uuid4(),
                    event_type="JOB_CREATED",
                    payload={"job_id": "job-1"},
                    publish_attempts=0,
                ),
                OutboxEvent(
                    aggregate_type="JOB",
                    aggregate_id=uuid4(),
                    event_type="JOB_CREATED",
                    payload={"job_id": "job-2"},
                    publish_attempts=2,
                ),
            ]
        )
        db.commit()

    fake_redis = FakeRedis()

    with session_factory() as db:
        metrics = get_queue_metrics(db, fake_redis)

    assert metrics["total_queued_jobs"] == 6
    assert metrics["priority_counts"]["1"] == 2
    assert metrics["priority_counts"]["5"] == 3
    assert metrics["priority_counts"]["10"] == 1
    assert metrics["event_stream_length"] == 8
    assert metrics["unpublished_outbox_events"] == 2
    assert metrics["failed_outbox_events"] == 1
