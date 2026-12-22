"""Read-only match endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.match_service import ball_json, balls_after, load_current_game, match_json
from app.models import Match

router = APIRouter(prefix="/api/matches", tags=["matches"])
Session = Annotated[AsyncSession, Depends(get_session)]


async def get_match(match_id: str, session: Session) -> Match:
    """Shared by every /matches/{match_id} route, so an unknown match is always a 404."""
    match = await session.get(Match, match_id)
    if match is None:
        raise HTTPException(404, "Match not found")
    return match


CurrentMatch = Annotated[Match, Depends(get_match)]


@router.get("")
async def list_matches(session: Session) -> dict:
    matches = await session.scalars(select(Match).order_by(Match.created_at))
    return {"matches": [match_json(m, *await load_current_game(session, m)) for m in matches.all()]}


@router.get("/{match_id}")
async def scorecard(match: CurrentMatch, session: Session) -> dict:
    return match_json(match, *await load_current_game(session, match))


@router.get("/{match_id}/balls")
async def list_balls(match: CurrentMatch, session: Session, since: Annotated[int, Query(ge=0, le=2**31 - 1)] = 0) -> dict:
    balls, has_more = await balls_after(session, match.id, since)
    return {"balls": [ball_json(b) for b in balls], "hasMore": has_more}
