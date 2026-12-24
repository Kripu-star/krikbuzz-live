"""The ball simulator: keeps the demo match live forever. Run with `python -m app.simulator`.

It is its own process, not part of the API, so running two API copies never
produces two competing matches.
"""

import asyncio
import logging
import os
import random

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal, engine
from app.live import REDIS_URL, publish, simulate_key
from app.match_service import ball_json, load_current_game, new_game, record_ball
from app.models import Ball, Match
from app.predictions import leaderboard, score_over
from app.scoring import BALLS_PER_OVER, Delivery, Game

log = logging.getLogger("simulator")

DEMO = {"id": "demo", "name": "Krikbuzz Demo T10", "team_a": "MUM", "team_b": "BLR", "max_overs": 10}
# The brief asks for a ball at least every 3 s. 2.5 leaves room for a slow write.
BALL_INTERVAL = float(os.environ.get("BALL_INTERVAL_SECONDS", "2.5"))
SIMULATOR_LOCK = 710_001  # any fixed number, as long as every simulator uses the same one

# (delivery, weight): roughly how often each thing happens in a T10
OUTCOMES: list[tuple[Delivery, int]] = [
    (Delivery(), 30),
    (Delivery(runs_bat=1), 33),
    (Delivery(runs_bat=2), 8),
    (Delivery(runs_bat=3), 1),
    (Delivery(runs_bat=4), 11),
    (Delivery(runs_bat=6), 6),
    (Delivery(extra_type="wide", extra_runs=1), 3),
    (Delivery(extra_type="noball", extra_runs=1), 1),
    (Delivery(extra_type="legbye", extra_runs=1), 1),
    (Delivery(extra_type="bye", extra_runs=1), 1),
    (Delivery(wicket="caught"), 3),
    (Delivery(wicket="bowled"), 1),
    (Delivery(wicket="lbw"), 1),
    (Delivery(wicket="runout"), 1),
]
FREE_HIT_OUTCOMES = [(d, w) for d, w in OUTCOMES if d.wicket in (None, "runout")]


def next_delivery(game: Game, rng: random.Random) -> Delivery:
    game.start_next_innings_if_due()
    outcomes = FREE_HIT_OUTCOMES if game.current.free_hit else OUTCOMES
    deliveries, weights = zip(*outcomes)
    return rng.choices(deliveries, weights)[0]


class Simulator:
    """Holds the game in memory, but only as a copy: the balls table is the truth."""

    def __init__(self, match: Match, game: Game, game_no: int, last_seq: int, rng: random.Random | None = None):
        self.match, self.game, self.game_no, self.last_seq = match, game, game_no, last_seq
        self.rng = rng or random.Random()
        self.over_result: dict | None = None  # set when the last ball ended an over

    @classmethod
    async def resume(cls, session: AsyncSession, rng: random.Random | None = None) -> "Simulator":
        """Create the demo match if needed, then pick up exactly where the last run stopped."""
        await session.execute(insert(Match).values(**DEMO).on_conflict_do_nothing())
        await session.commit()
        match = await session.get_one(Match, DEMO["id"])
        return cls(match, *await load_current_game(session, match), rng=rng)

    async def bowl(self, session: AsyncSession) -> Ball:
        """Bowl one ball and save it. It is in the database before anyone hears about it."""
        if self.game.is_complete:
            self.game_no += 1
            self.game = new_game(self.match, self.game_no)
        delivery = next_delivery(self.game, self.rng)
        ball = record_ball(self.match.id, self.game, self.game_no, self.last_seq + 1, delivery)
        # Waits for any prediction being saved right now. See save_prediction().
        await session.execute(select(Match.id).where(Match.id == self.match.id).with_for_update())
        session.add(ball)
        await session.flush()
        over_ended = ball.next_striker is None or self.game.current.legal_balls % BALLS_PER_OVER == 0 and delivery.is_legal
        self.over_result = await score_over(session, ball) if over_ended else None
        await session.commit()
        self.last_seq = ball.seq
        return ball


async def announce(redis: Redis, match_id: str, message: dict) -> None:
    """Tell the API copies about something already saved. If Redis is down the match
    carries on, and fans pick it up from the database."""
    try:
        async with asyncio.timeout(1):
            await publish(redis, match_id, message)
    except (RedisError, OSError, TimeoutError) as error:
        log.warning("%s saved but not announced: %r", message["type"], error)


async def wait_for_next_ball(redis: Redis, match_id: str, seconds: float) -> bool:
    """Wait until the next ball is due. Returns True early if an admin asked for one now."""
    clock = asyncio.get_running_loop()
    due = clock.time() + seconds
    try:
        # Redis stops waiting a little before the ball is due. The outer timeout is only
        # for when Redis hangs. (To Redis, a timeout of 0 would mean "wait forever".)
        async with asyncio.timeout_at(due):
            if seconds > 0.2 and await redis.blpop([simulate_key(match_id)], timeout=seconds - 0.1):
                return True
    except (RedisError, OSError, TimeoutError):
        pass  # Redis is only needed for admin requests: the match keeps its own time
    await asyncio.sleep(due - clock.time())
    return False


async def main() -> None:
    redis = Redis.from_url(REDIS_URL)
    # Only one simulator may run. A second one waits here until the first one's
    # connection closes, and Postgres releases the lock even if it crashed.
    async with engine.connect() as lock:
        await lock.execute(text("SELECT pg_advisory_lock(:key)"), {"key": SIMULATOR_LOCK})
        await lock.commit()

        async with SessionLocal() as session:
            simulator = await Simulator.resume(session)
        log.info("live: game %s, after seq %s", simulator.game_no, simulator.last_seq)

        # Any error ends the process on purpose. Docker restarts it and resume()
        # rebuilds the game from the database, so memory can't drift from the truth.
        clock = asyncio.get_running_loop()
        next_at = clock.time()
        while True:
            async with SessionLocal() as session:
                ball = await simulator.bowl(session)
                await announce(redis, ball.match_id, ball_json(ball))
                if simulator.over_result:
                    # Everyone gets the new leaderboard in this one message, so an over
                    # ending doesn't make every fan's phone ask for it at the same moment.
                    top = await leaderboard(session, ball.match_id)
                    await announce(redis, ball.match_id, simulator.over_result | {"leaderboard": top})
            # Aim at fixed times, so slow writes don't add up. After a long stall, start afresh
            # instead of rushing through the balls that were due.
            next_at = max(next_at + BALL_INTERVAL, clock.time())
            if await wait_for_next_ball(redis, simulator.match.id, next_at - clock.time()):
                next_at = clock.time()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    asyncio.run(main())
