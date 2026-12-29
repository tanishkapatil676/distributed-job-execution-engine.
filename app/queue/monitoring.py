from typing import Any, cast

import redis
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.outbox_event import OutboxEvent
from app.queue.dispatcher import JOB_EVENTS_STREAM
from app.queue.scheduler import READY_QUEUE_PREFIX


def get_queue_metrics(
    db: Session,
    redis_client: redis.Redis,
) -> dict[str, Any]:
    priority_counts = {
        str(priority): int(
            cast(Any, redis_client).zcard(f"{READY_QUEUE_PREFIX}{priority}")
        )
        for priority in range(1, 11)
    }

    total_queued = sum(priority_counts.values())

    stream_length = int(cast(Any, redis_client).xlen(JOB_EVENTS_STREAM))

    unpublished_count = db.scalar(
        select(func.count())
        .select_from(OutboxEvent)
        .where(OutboxEvent.published_at.is_(None))
    ) or 0

    failed_count = db.scalar(
        select(func.count())
        .select_from(OutboxEvent)
        .where(
            OutboxEvent.published_at.is_(None),
            OutboxEvent.publish_attempts > 0,
        )
    ) or 0

    return {
        "total_queued_jobs": total_queued,
        "priority_counts": priority_counts,
        "event_stream_length": stream_length,
        "unpublished_outbox_events": int(unpublished_count),
        "failed_outbox_events": int(failed_count),
    }
