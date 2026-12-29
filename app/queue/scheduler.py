import json
from typing import Any, cast
from uuid import UUID

import redis
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.job import Job

JOB_EVENTS_STREAM = "job:events"
READY_JOBS_STREAM = "job:ready"
SCHEDULER_GROUP = "job-schedulers"

SCHEDULE_JOB_SCRIPT = """
if redis.call('EXISTS', KEYS[2]) == 1 then
    return 'DUPLICATE'
end

local message_id = redis.call(
    'XADD', KEYS[1], '*',
    'job_id', ARGV[1],
    'job_type', ARGV[2],
    'priority', ARGV[3],
    'payload', ARGV[4]
)

redis.call('SET', KEYS[2], '1')
return message_id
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
        2,
        READY_JOBS_STREAM,
        f"job:scheduled:{job.id}",
        str(job.id),
        job.job_type,
        str(job.priority),
        json.dumps(job.payload, sort_keys=True),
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
