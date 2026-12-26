"""Live fan-out: simulator -> Redis -> the hub in every API copy -> each fan's queue.

Redis carries a message between processes. The hub carries it to the fans
connected to this process.
"""

import asyncio
import json
import logging
import os
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from redis.asyncio import Redis
from redis.exceptions import RedisError

log = logging.getLogger("uvicorn.error")

REDIS_URL = os.environ["REDIS_URL"]
CHANNEL_PREFIX = "match:"
# Messages one fan may fall behind by before we drop them. They reconnect and replay.
FAN_QUEUE_SIZE = 256


@dataclass(frozen=True)
class Message:
    text: str  # the exact JSON every fan receives, built once and not once per fan
    seq: int | None  # only balls have one


@dataclass(eq=False)  # compared by identity, so fans can live in a set
class Fan:
    queue: asyncio.Queue[Message] = field(default_factory=lambda: asyncio.Queue(FAN_QUEUE_SIZE))
    too_slow: asyncio.Event = field(default_factory=asyncio.Event)


class Hub:
    """The fans connected to this process, grouped by match."""

    def __init__(self) -> None:
        self.rooms: dict[str, set[Fan]] = defaultdict(set)

    @contextmanager
    def join(self, match_id: str) -> Iterator[Fan]:
        """From this moment every new message lands in the fan's queue."""
        fan = Fan()
        self.rooms[match_id].add(fan)
        try:
            yield fan
        finally:
            self.rooms[match_id].discard(fan)
            if not self.rooms[match_id]:
                del self.rooms[match_id]

    def broadcast(self, match_id: str, text: str) -> None:
        """Queue a message for every fan. Never waits, so one slow fan can't delay the rest."""
        message = Message(text, json.loads(text).get("seq"))
        for fan in self.rooms.get(match_id, ()):
            try:
                fan.queue.put_nowait(message)
            except asyncio.QueueFull:
                fan.too_slow.set()  # their connection handler sees this and hangs up


hub = Hub()

# Connects on first use. For quick commands only: relay_from_redis has its own connection.
redis_client = Redis.from_url(REDIS_URL, decode_responses=True)


def get_redis() -> Redis:
    """FastAPI dependency, so tests can swap in a fake one."""
    return redis_client


def simulate_key(match_id: str) -> str:
    """The Redis list where admins leave requests for the simulator."""
    return f"simulate:{match_id}"


def watching_key(match_id: str) -> str:
    """Exists in Redis only while someone has this match open."""
    return f"watching:{match_id}"


async def announce_viewers() -> None:
    """Runs in every API copy. AI commentary costs requests, so it is only written while this key exists."""
    while True:
        try:
            for match_id in list(hub.rooms):
                await redis_client.set(watching_key(match_id), 1, ex=15)
        except (RedisError, OSError):
            pass  # relay_from_redis already logs that Redis is away
        await asyncio.sleep(3)


async def publish(redis: Redis, match_id: str, message: dict) -> None:
    """Announce a message to every API copy."""
    await redis.publish(CHANNEL_PREFIX + match_id, json.dumps(message))


async def relay_from_redis() -> None:
    """Runs for as long as the API does: hands everything Redis announces to the hub."""
    while True:
        try:
            async with Redis.from_url(REDIS_URL, decode_responses=True) as redis, redis.pubsub() as pubsub:
                await pubsub.psubscribe(CHANNEL_PREFIX + "*")
                async for event in pubsub.listen():
                    if event["type"] == "pmessage":
                        hub.broadcast(event["channel"].removeprefix(CHANNEL_PREFIX), event["data"])
        except (RedisError, OSError) as error:
            # Balls announced meanwhile are not lost: they are in Postgres, and each
            # fan's connection notices the jump in seq and fills the gap from there.
            log.warning("Redis connection lost, retrying: %s", error)
        await asyncio.sleep(1)
