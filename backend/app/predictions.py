"""Predictions: guess how many runs the next over brings.

An over is locked from the moment its first ball is saved. The server decides that,
never the fan's phone, which can be behind or lying.
"""

from sqlalchemy import case, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.match_service import current_game_no
from app.models import Ball, Match, Prediction, User

BUCKETS = ["0-5", "6-10", "11+"]  # in order, so neighbours sit side by side
POINTS_RIGHT, POINTS_NEXT_BUCKET = 10, 3
LEADERBOARD_SIZE = 10


class OverLocked(Exception):
    pass


class AlreadyPredicted(Exception):
    pass


def bucket_for(runs: int) -> str:
    return BUCKETS[0] if runs <= 5 else BUCKETS[1] if runs <= 10 else BUCKETS[2]


def points_for(guess: str, actual: str) -> int:
    distance = abs(BUCKETS.index(guess) - BUCKETS.index(actual))
    return {0: POINTS_RIGHT, 1: POINTS_NEXT_BUCKET}.get(distance, 0)


async def save_prediction(session: AsyncSession, match_id: str, user_id: int, innings: int, over: int, bucket: str) -> Prediction:
    # The simulator takes this row's exclusive lock to save a ball, and we take a shared
    # one: fans don't block each other, but no ball can be saved between our check below
    # and our commit. Without it, a guess could slip in just after the over began.
    await session.execute(select(Match.id).where(Match.id == match_id).with_for_update(read=True))
    game = await current_game_no(session, match_id)
    # Any later ball means this over has started, or has been passed (an innings can end early).
    started = await session.scalar(
        select(Ball.seq)
        .where(Ball.match_id == match_id, Ball.game == game)
        .where((Ball.innings > innings) | ((Ball.innings == innings) & (Ball.over >= over)))
        .limit(1)
    )
    if started:
        raise OverLocked
    prediction = Prediction(match_id=match_id, user_id=user_id, game=game, innings=innings, over=over, bucket=bucket)
    session.add(prediction)
    try:
        await session.commit()
    except IntegrityError:  # the unique constraint: one prediction per fan per over
        raise AlreadyPredicted from None
    return prediction


async def score_over(session: AsyncSession, last_ball: Ball) -> dict:
    """Give out the points for an over that has just ended. The caller commits this together
    with the ball, so a crash can't leave an over unscored or score it twice."""
    b = last_ball
    this_over = (Ball.match_id == b.match_id, Ball.game == b.game, Ball.innings == b.innings, Ball.over == b.over)
    runs = await session.scalar(select(func.sum(Ball.runs_bat + Ball.extra_runs)).where(*this_over))
    actual = bucket_for(runs)
    await session.execute(
        update(Prediction)
        .where(
            Prediction.match_id == b.match_id, Prediction.game == b.game,
            Prediction.innings == b.innings, Prediction.over == b.over,
        )
        .values(points=case({guess: points_for(guess, actual) for guess in BUCKETS}, value=Prediction.bucket))
    )
    return {"type": "over_result", "matchId": b.match_id, "game": b.game, "innings": b.innings,
            "over": b.over, "runs": runs, "bucket": actual}


async def leaderboard(session: AsyncSession, match_id: str) -> list[dict]:
    """The top fans of a match. Shows names, never emails."""
    points = func.sum(Prediction.points)
    rows = await session.execute(
        select(
            func.rank().over(order_by=points.desc()).label("rank"), User.id, User.name, points.label("points"),
            func.count().label("scored"), func.count().filter(Prediction.points == POINTS_RIGHT).label("correct"),
        )
        .join(User)
        .where(Prediction.match_id == match_id, Prediction.points.is_not(None))
        .group_by(User.id)
        .order_by(points.desc(), User.id)
        .limit(LEADERBOARD_SIZE)
    )
    return [
        {"rank": r.rank, "userId": r.id, "name": r.name, "points": r.points, "predictions": r.scored, "correct": r.correct}
        for r in rows
    ]


async def my_predictions(session: AsyncSession, match_id: str, user_id: int) -> dict:
    """A fan's guesses in the current game, and their total over the whole match."""
    mine = (Prediction.match_id == match_id, Prediction.user_id == user_id)
    game = await current_game_no(session, match_id)
    rows = await session.scalars(
        select(Prediction).where(*mine, Prediction.game == game).order_by(Prediction.innings, Prediction.over)
    )
    total = await session.scalar(select(func.coalesce(func.sum(Prediction.points), 0)).where(*mine))
    return {"game": game, "predictions": [prediction_json(p) for p in rows], "totalPoints": total}


def prediction_json(p: Prediction) -> dict:
    # points stays null until the over ends
    return {"game": p.game, "innings": p.innings, "over": p.over, "bucket": p.bucket, "points": p.points}
