import json
from typing import Any, cast
from uuid import UUID

import redis
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.job import Job

JOB_EVENTS_STREAM = "job:events"
READY_QUEUE_PREFIX = "job:ready:priority:"
READY_JOB_DATA = "job:ready:data"
READY_SEQUENCE = "job:ready:sequence"
SCHEDULER_GROUP = "job-schedulers"

SCHEDULE_JOB_SCRIPT = """
if redis.call('EXISTS', KEYS[1]) == 1 then
    return 'DUPLICATE'
end

local sequence = redis.call('INCR', KEYS[2])

redis.call('ZADD', KEYS[3], sequence, ARGV[1])
redis.call('HSET', KEYS[4], ARGV[1], ARGV[2])

redis.call('SET', KEYS[1], '1')

return sequence
"""


def ensure_scheduler_group(redis_client: redis.Redis) -> None:
    try:
        redis_client.xgroup_create(
            JOB_EVENTS_STREAM,
            SCHEDULER_GROUP,
            id="0",
            mkstream=True,
        )
    except redis.ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise


def schedule_job_event(
    db: Session,
    redis_client: redis.Redis,
    message_id: str,
    fields: dict[str, Any],
) -> bool:
    if fields.get("event_type") != "JOB_CREATED":
        redis_client.xack(
            JOB_EVENTS_STREAM,
            SCHEDULER_GROUP,
            message_id,
        )
        return False

    event_payload = json.loads(fields["payload"])
    job_id = UUID(event_payload["job_id"])

    job = db.scalar(
        select(Job).where(Job.id == job_id)
    )

    if job is None or job.status != "QUEUED":
        redis_client.xack(
            JOB_EVENTS_STREAM,
            SCHEDULER_GROUP,
            message_id,
        )
        return False

    redis_client.eval(
        SCHEDULE_JOB_SCRIPT,
        4,
        f"job:scheduled:{job.id}",
        READY_SEQUENCE,
        f"{READY_QUEUE_PREFIX}{job.priority}",
        READY_JOB_DATA,
        str(job.id),
        json.dumps(
            {
                "job_id": str(job.id),
                "job_type": job.job_type,
                "priority": job.priority,
                "payload": job.payload,
            },
            sort_keys=True,
        ),
    )

    redis_client.xack(
        JOB_EVENTS_STREAM,
        SCHEDULER_GROUP,
        message_id,
    )

    return True




def process_job_events(
    db: Session,
    redis_client: redis.Redis,
    consumer_name: str,
    batch_size: int = 10,
) -> int:
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1.")

    ensure_scheduler_group(redis_client)

    messages = cast(Any, redis_client).xreadgroup(
        SCHEDULER_GROUP,
        consumer_name,
        {JOB_EVENTS_STREAM: ">"},
        count=batch_size,
    )

    scheduled_count = 0

    for _, entries in messages:
        for message_id, fields in entries:
            if schedule_job_event(
                db,
                redis_client,
                message_id,
                fields,
            ):
                scheduled_count += 1

    return scheduled_count


def recover_pending_job_events(
    db: Session,
    redis_client: redis.Redis,
    consumer_name: str,
    min_idle_time_ms: int = 60000,
    batch_size: int = 10,
) -> int:
    if min_idle_time_ms < 0:
        raise ValueError("min_idle_time_ms cannot be negative.")

    if batch_size < 1:
        raise ValueError("batch_size must be at least 1.")

    ensure_scheduler_group(redis_client)

    result = cast(Any, redis_client).xautoclaim(
        JOB_EVENTS_STREAM,
        SCHEDULER_GROUP,
        consumer_name,
        min_idle_time_ms,
        "0-0",
        count=batch_size,
    )

    _, entries, _ = result

    recovered_count = 0

    for message_id, fields in entries:
        if schedule_job_event(
            db,
            redis_client,
            message_id,
            fields,
        ):
            recovered_count += 1

    return recovered_count
