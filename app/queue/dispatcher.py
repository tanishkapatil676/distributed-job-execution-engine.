import json
from datetime import UTC, datetime
from typing import Any, cast

import redis
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.outbox_event import OutboxEvent

JOB_EVENTS_STREAM = "job:events"


def dispatch_outbox_batch(
    db: Session,
    redis_client: redis.Redis,
    batch_size: int = 100,
) -> int:
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1.")

    published_count = 0

    for _ in range(batch_size):
        event_id = None

        try:
            with db.begin():
                event = db.scalar(
                    select(OutboxEvent)
                    .where(OutboxEvent.published_at.is_(None))
                    .order_by(OutboxEvent.created_at, OutboxEvent.id)
                    .limit(1)
                    .with_for_update(skip_locked=True)
                )

                if event is None:
                    break

                event_id = event.id

                fields: dict[
                    str | bytes | int | float,
                    str | bytes | int | float,
                ] = {
                    "outbox_event_id": str(event.id),
                    "aggregate_type": event.aggregate_type,
                    "aggregate_id": str(event.aggregate_id),
                    "event_type": event.event_type,
                    "payload": json.dumps(event.payload, sort_keys=True),
                    "created_at": event.created_at.isoformat(),
                }

                redis_client.xadd(
                    JOB_EVENTS_STREAM,
                    cast(Any, fields),
                )

                event.publish_attempts += 1
                event.published_at = datetime.now(UTC)

        except Exception:
            if event_id is not None:
                with db.begin():
                    failed_event = db.scalar(
                        select(OutboxEvent)
                        .where(OutboxEvent.id == event_id)
                        .with_for_update()
                    )

                    if failed_event is not None:
                        failed_event.publish_attempts += 1

            raise

        published_count += 1

    return published_count
