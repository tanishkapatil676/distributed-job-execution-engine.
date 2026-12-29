import redis

from app.core.config import REDIS_URL

redis_client: redis.Redis = redis.Redis.from_url(
    REDIS_URL,
    decode_responses=True,
    socket_connect_timeout=5,
    socket_timeout=5,
)


def check_redis_connection() -> bool:
    return bool(redis_client.ping())
