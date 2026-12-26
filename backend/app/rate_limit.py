"""Rate limits, counted in Redis so both API copies share one count."""

import time
import uuid

from redis.asyncio import Redis


async def allow(redis: Redis, key: str, limit: int, seconds: float) -> bool:
    """True if this is within `limit` actions in the last `seconds`.

    A sliding window: we keep the time of each recent action. Counting per clock
    period instead would let someone send 5 at 0:09 and 5 more at 0:10.
    """
    now, entry = time.time(), uuid.uuid4().hex
    async with redis.pipeline(transaction=True) as pipe:  # Redis runs these as one step
        pipe.zremrangebyscore(key, 0, now - seconds)
        pipe.zadd(key, {entry: now})
        pipe.zcard(key)
        pipe.expire(key, int(seconds) + 1)
        _, _, count, _ = await pipe.execute()
    if count > limit:
        await redis.zrem(key, entry)  # a refused try doesn't use up the next window
        return False
    return True
