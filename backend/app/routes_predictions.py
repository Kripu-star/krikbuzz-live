"""Prediction endpoints."""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import predictions
from app.auth import CurrentUser
from app.routes_matches import CurrentMatch, Session

router = APIRouter(prefix="/api/matches/{match_id}", tags=["predictions"])


class PredictionBody(BaseModel):
    innings: Annotated[int, Field(ge=1, le=2)]
    over: Annotated[int, Field(ge=1)]  # counts from 1, like `over` on every ball
    bucket: Literal["0-5", "6-10", "11+"]


@router.post("/predictions", status_code=201)
async def predict(user: CurrentUser, match: CurrentMatch, session: Session, body: PredictionBody) -> dict:
    if body.over > match.max_overs:
        raise HTTPException(422, f"This match has {match.max_overs} overs an innings")
    try:
        saved = await predictions.save_prediction(session, match.id, user.id, body.innings, body.over, body.bucket)
    except predictions.OverLocked:
        raise HTTPException(409, "Too late: that over has already started") from None
    except predictions.AlreadyPredicted:
        raise HTTPException(409, "You've already predicted this over") from None
    return {"prediction": predictions.prediction_json(saved)}


@router.get("/predictions")
async def mine(user: CurrentUser, match: CurrentMatch, session: Session) -> dict:
    return await predictions.my_predictions(session, match.id, user.id)


@router.get("/leaderboard")
async def leaderboard(match: CurrentMatch, session: Session) -> dict:
    return {"leaderboard": await predictions.leaderboard(session, match.id)}
