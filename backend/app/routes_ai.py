"""The AI endpoints: a match's commentary, and "Ask the match"."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, StringConstraints
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import select

from app.ask import answer_question
from app.facts import match_facts
from app.live import get_redis
from app.llm import NoModelAvailable
from app.match_service import current_game_no, delivery_of, game_balls, new_game
from app.models import Ball, Commentary, InningsSummary
from app.rate_limit import allow
from app.routes_matches import CurrentMatch, Session
from app.summary import summary_json

router = APIRouter(prefix="/api/matches/{match_id}", tags=["ai"])

QUESTIONS, SECONDS = 10, 60


class AskBody(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


@router.get("/commentary")
async def commentary(match: CurrentMatch, session: Session) -> dict:
    """The lines for the current game. New ones arrive over the WebSocket."""
    rows = await session.execute(
        select(Commentary.seq, Commentary.text)
        .join(Ball, (Ball.match_id == Commentary.match_id) & (Ball.seq == Commentary.seq))
        .where(Ball.match_id == match.id, Ball.game == await current_game_no(session, match.id))
        .order_by(Commentary.seq)
    )
    return {"lines": [{"seq": seq, "text": text} for seq, text in rows]}


@router.get("/summary")
async def latest_summary(match: CurrentMatch, session: Session) -> dict:
    """The newest innings summary, or null. The next one arrives over the WebSocket."""
    row = await session.scalar(
        select(InningsSummary).where(InningsSummary.match_id == match.id)
        .order_by(InningsSummary.game.desc(), InningsSummary.innings.desc()).limit(1)
    )
    return {"summary": summary_json(row) if row else None}


@router.post("/ask")
async def ask(
    match: CurrentMatch, session: Session, request: Request, redis: Annotated[Redis, Depends(get_redis)], body: AskBody
) -> dict:
    # No login needed, so the limit is per address: one visitor can't use up everyone's free AI requests.
    try:
        allowed = await allow(redis, f"ask-limit:{request.client.host}", QUESTIONS, SECONDS)
    except RedisError:
        raise HTTPException(503, "Ask the match is taking a short break. Try again soon.") from None
    if not allowed:
        raise HTTPException(429, "That's a lot of questions. Try again in a minute.", headers={"Retry-After": str(SECONDS)})

    game_no = await current_game_no(session, match.id)
    balls = await game_balls(session, match.id, game_no)
    last_game = None
    if earlier := await game_balls(session, match.id, game_no - 1):
        last_game = new_game(match, game_no - 1)
        for ball in earlier:
            last_game.apply(delivery_of(ball))
    facts = match_facts(match, balls, last_game if last_game and last_game.is_complete else None)
    await session.commit()  # hand the database connection back while the AI thinks

    try:
        result = await answer_question(body.question, facts)
    except NoModelAvailable:
        raise HTTPException(503, "The AI is busy right now. Try again in a minute.") from None
    return {"answer": result.answer, "answerable": result.answerable, "sources": result.sources}
