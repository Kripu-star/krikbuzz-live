"""AI commentary: one line for every ball. Run with `python -m app.commentary`.

A process of its own, so a slow AI can never hold up the match. It follows behind the feed:
every few seconds it writes lines for the newest balls that don't have one yet, together in
one request. Until a line arrives, or if the AI is down, fans see the plain description.
"""

import asyncio
import json
import logging
import re
from collections import Counter

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from app.db import SessionLocal, engine
from app.facts import ball_facts
from app.grounding import is_grounded
from app.live import REDIS_URL, publish, watching_key
from app.llm import Model, NoModelAvailable, complete
from app.match_service import current_game_no, game_balls
from app.models import Commentary, Match

log = logging.getLogger("commentary")

MODELS = [
    Model("gemini", "gemini-3.5-flash-lite"),  # quick and good, but 500 free requests a day
    Model("gemini", "gemma-4-26b-a4b-it"),  # 14,400 a day, but often too busy to answer
    Model("gemini", "gemma-4-31b-it"),
]
SECONDS_BETWEEN = 10  # about four balls per request: 500 requests cover 80 minutes with someone watching
BALLS_PER_REQUEST = 10
MAX_TRIES = 2  # per ball: a line that keeps failing the check isn't worth more requests
COMMENTARY_LOCK = 710_002

SYSTEM = """You are a lively cricket commentator. For each ball, write one line of commentary, at most 18 words.

Use only the facts given for that ball. You can't see the match, so never describe anything the facts \
don't say: no shot names, no direction or fielders, no type or speed of delivery, no crowd, no weather. \
Never add a number that isn't in that ball's facts. Get the outcome exactly right.
Vary the wording, and don't start every line with a name. Mention the score or the chase only when it adds drama.

Reply with only a JSON object from ball id to line, like {"812": "Two more to Rane, and he keeps the board ticking."}"""

# Things the ball data can't know. A line with any of these was made up.
INVENTED = re.compile(
    r"\b(covers?|mid-?wicket|mid-?on|mid-?off|square|fine leg|third man|long-?on|long-?off|(at|in|the|first|second) slips?|gully|point|"
    r"pull(s|ed)?|driv(e|es|en|ing)|drove|cuts?|sweeps?|swept|hook(s|ed)?|flick(s|ed)?|loft(s|ed)?|edge[sd]?|"
    r"defen(d|ds|ded|ce)|block(s|ed)?|yorker|bouncer|full toss|googly|spin(s|ner|ning)?|swing(s|ing)?|pace|crowd|stands|ropes?|div(e|es|ing)|"
    r"fielders?|keeper|stumps?|straight|ground)\b",
    re.IGNORECASE,
)


def check_lines(answer: str, facts: dict[int, str]) -> dict[int, str]:
    """The lines worth keeping: about a ball we asked for, and saying nothing its facts don't."""
    found = re.search(r"\{.*\}", answer, re.DOTALL)
    if not found:
        raise ValueError("no JSON")
    good = {}
    for seq, line in json.loads(found[0]).items():
        fact = facts.get(int(seq))
        if not fact or not isinstance(line, str):
            continue
        line = " ".join(line.split())
        if 0 < len(line) <= 200 and is_grounded(line, fact) and not INVENTED.search(line):
            good[int(seq)] = line
        else:
            log.info("dropped a line for ball %s: %r (facts: %s)", seq, line, fact)
    return good


async def write_lines(redis: Redis, match_id: str, tries: Counter) -> int:
    """One round. Returns how many lines were written."""
    async with SessionLocal() as session:
        match = await session.get_one(Match, match_id)
        balls = await game_balls(session, match_id, await current_game_no(session, match_id))
        if not balls:
            return 0
        done = set(await session.scalars(
            select(Commentary.seq).where(Commentary.match_id == match_id, Commentary.seq >= balls[0].seq)
        ))
    # Newest first, so the live balls never wait for the older ones to be filled in.
    todo = [b.seq for b in reversed(balls) if b.seq not in done and tries[b.seq] < MAX_TRIES][:BALLS_PER_REQUEST]
    if not todo:
        return 0
    everything = ball_facts(match, balls)
    facts = {seq: everything[seq] for seq in sorted(todo)}
    prompt = "\n".join(f"{seq}: {fact}" for seq, fact in facts.items())

    # The database session is closed by now: it isn't held while the AI thinks.
    try:
        lines = await complete(MODELS, SYSTEM, prompt, lambda answer: check_lines(answer, facts), max_tokens=900, timeout=8)
    except NoModelAvailable:
        return 0  # not counted as a try: the balls are picked up again when a model is back
    tries.update(facts.keys() - lines.keys())
    if not lines:
        return 0

    async with SessionLocal() as session:
        rows = [{"match_id": match_id, "seq": seq, "text": line} for seq, line in lines.items()]
        await session.execute(insert(Commentary).values(rows).on_conflict_do_nothing())
        await session.commit()
    message = {"type": "commentary", "matchId": match_id, "lines": [{"seq": s, "text": t} for s, t in lines.items()]}
    await publish(redis, match_id, message)
    return len(lines)


async def main() -> None:
    redis = Redis.from_url(REDIS_URL, decode_responses=True)
    # Two of these would pay for every line twice, so the second one waits, like the simulator.
    async with engine.connect() as lock:
        await lock.execute(text("SELECT pg_advisory_lock(:key)"), {"key": COMMENTARY_LOCK})
        await lock.commit()
        log.info("ready")
        tries: Counter = Counter()
        while True:
            pause = asyncio.create_task(asyncio.sleep(SECONDS_BETWEEN))
            try:
                async with SessionLocal() as session:
                    match_ids = list(await session.scalars(select(Match.id)))
                for match_id in match_ids:
                    if await redis.exists(watching_key(match_id)):
                        await write_lines(redis, match_id, tries)
            except (RedisError, OSError) as error:
                log.warning("Redis is away, trying again: %s", error)
            await pause


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(main())
