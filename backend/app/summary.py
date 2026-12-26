"""The AI's summary of a finished innings: one sentence and three highlights.

Written by the commentary process, once per innings. Like an answer in "Ask the match",
each highlight must name the facts it used, and is checked against them.
"""

import json
import logging
import re
from collections import Counter

from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.db import SessionLocal
from app.facts import finished_innings_facts
from app.grounding import INVENTED, is_grounded
from app.live import publish
from app.llm import Model, NoModelAvailable, complete
from app.match_service import current_game_no, game_balls
from app.models import InningsSummary, Match
from app.scoring import overs_text

log = logging.getLogger("commentary")

MODELS = [
    Model("gemini", "gemini-3.5-flash-lite"),
    Model("gemini", "gemini-3.1-flash-lite"),
    Model("gemini", "gemma-4-26b-a4b-it"),
]
HIGHLIGHTS = 3
MAX_TRIES = 3  # per innings

SYSTEM = """You sum up one innings of a cricket match for fans who missed it, using only the numbered facts you are given.

- Write one summary sentence of at most 30 words, then exactly 3 highlights of at most 20 words each.
- Choose highlights that tell the story: the best batting, the best bowling, the over that turned it.
- Copy numbers from the facts exactly. Never add up, compare or work out a number yourself. Write numbers as digits.
- Sound like a match report. Don't write "innings 1" or "innings 2", list single balls, or mention zeros.
- You didn't see the match. No shot names, fielders, directions, types of delivery, crowd or weather.

Reply with only this JSON, naming the facts behind each highlight:
{"summary": "...", "highlights": [{"facts": [4], "text": "..."}, {"facts": [9, 15], "text": "..."}, {"facts": [21], "text": "..."}]}"""


def check_summary(answer: str, facts: list[str]) -> tuple[str, list[str]]:
    """All or nothing: one unsupported sentence and the whole summary is refused."""
    found = re.search(r"\{.*\}", answer, re.DOTALL)
    data = json.loads(found[0]) if found else {}
    text = " ".join(str(data["summary"]).split())
    checks = [(text, " ".join(facts))]
    for item in data["highlights"]:
        used = [facts[n - 1] for n in item["facts"] if isinstance(n, int) and 1 <= n <= len(facts)]
        checks.append((" ".join(str(item["text"]).split()), " ".join(used)))
    if len(checks) != HIGHLIGHTS + 1:
        raise ValueError("wrong number of highlights")
    for sentence, support in checks:
        if not 0 < len(sentence) <= 300 or not is_grounded(sentence, support) or INVENTED.search(sentence):
            raise ValueError(f"unsupported: {sentence!r}")
    return text, [sentence for sentence, _ in checks[1:]]


async def write_summary(redis: Redis, match_id: str, tries: Counter) -> bool:
    """Summarise the innings that finished last, if that hasn't been done. Returns whether it wrote one."""
    async with SessionLocal() as session:
        match = await session.get_one(Match, match_id)
        game_no = await current_game_no(session, match_id)
        balls = await game_balls(session, match_id, game_no)
        ends = [b for b in balls if b.next_striker is None]  # the last ball of an innings has nobody to face next
        if not ends:  # still the first innings, so look at how the previous game ended
            balls = await game_balls(session, match_id, game_no - 1)
            ends = [b for b in balls if b.next_striker is None]
        if not ends:
            return False
        end = ends[-1]
        done = await session.get(InningsSummary, (match_id, end.game, end.innings))
    if done or tries[key := (match_id, end.game, end.innings)] >= MAX_TRIES:
        return False

    facts = finished_innings_facts(match, balls, end.innings)
    prompt = "\n".join(f"{n}. {fact}" for n, fact in enumerate(facts, 1))
    try:
        text, highlights = await complete(
            MODELS, SYSTEM, prompt, lambda answer: check_summary(answer, facts), max_tokens=900, timeout=8
        )
    except NoModelAvailable:
        tries[key] += 1
        return False

    row = {
        "match_id": match_id, "game": end.game, "innings": end.innings, "batting_team": end.batting_team,
        "score": f"{end.score_runs}/{end.score_wickets} in {overs_text(end.score_legal_balls)} overs",
        "text": text, "highlights": highlights,
    }
    async with SessionLocal() as session:
        await session.execute(insert(InningsSummary).values(row).on_conflict_do_nothing())
        await session.commit()
    await publish(redis, match_id, {"type": "innings_summary", "summary": summary_json(InningsSummary(**row))})
    return True


def summary_json(s: InningsSummary) -> dict:
    return {
        "matchId": s.match_id, "game": s.game, "innings": s.innings, "battingTeam": s.batting_team,
        "score": s.score, "text": s.text, "highlights": s.highlights,
    }
