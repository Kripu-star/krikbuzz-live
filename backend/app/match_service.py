"""Reads and writes of match data, shared by the API and the simulator."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Ball, Match
from app.scoring import Delivery, Game, Innings, overs_text, run_rate
from app.teams import TEAMS

# Most balls sent in one reply. A client further behind asks again from the last seq it got.
MAX_BALLS_PER_PAGE = 5000


def new_game(match: Match, game_no: int) -> Game:
    """The teams take turns to bat first."""
    first, second = (match.team_a, match.team_b) if game_no % 2 else (match.team_b, match.team_a)
    return Game(first, second, {code: TEAMS[code]["players"] for code in (first, second)}, match.max_overs)


def record_ball(match_id: str, game: Game, game_no: int, seq: int, d: Delivery) -> Ball:
    """Apply a delivery to the game and return the row that describes it."""
    game.start_next_innings_if_due()
    inn = game.current
    ball = Ball(  # who, where and when: read before the delivery changes them
        match_id=match_id, seq=seq, game=game_no, innings=len(game.innings), over=inn.over, ball=inn.ball,
        batter=inn.striker, bowler=inn.bowler, runs_bat=d.runs_bat, extra_type=d.extra_type,
        extra_runs=d.extra_runs, wicket=d.wicket, batting_team=inn.batting_team,
    )
    game.apply(d)
    ball.score_runs, ball.score_wickets, ball.score_legal_balls = inn.runs, inn.wickets, inn.legal_balls
    if not inn.is_complete:
        ball.next_striker, ball.next_non_striker = inn.striker, inn.non_striker
    return ball


async def newest_seq(session: AsyncSession, match_id: str) -> int:
    return await session.scalar(select(func.max(Ball.seq)).where(Ball.match_id == match_id)) or 0


async def current_game_no(session: AsyncSession, match_id: str) -> int:
    newest = select(Ball.game).where(Ball.match_id == match_id).order_by(Ball.seq.desc()).limit(1)
    return await session.scalar(newest) or 1


async def load_current_game(session: AsyncSession, match: Match) -> tuple[Game, int, int]:
    """Rebuild the game in progress by replaying its balls. Returns (game, game number, last seq)."""
    game_no = await current_game_no(session, match.id)
    game, last_seq = new_game(match, game_no), 0
    for b in await game_balls(session, match.id, game_no):
        game.apply(delivery_of(b))
        last_seq = b.seq
    return game, game_no, last_seq


async def game_balls(session: AsyncSession, match_id: str, game_no: int) -> list[Ball]:
    query = select(Ball).where(Ball.match_id == match_id, Ball.game == game_no).order_by(Ball.seq)
    return list(await session.scalars(query))


def delivery_of(b: Ball) -> Delivery:
    return Delivery(b.runs_bat, b.extra_type, b.extra_runs, b.wicket)


async def balls_after(session: AsyncSession, match_id: str, since: int) -> tuple[list[Ball], bool]:
    """Every ball after `since`, in order. Returns (balls, whether there are more).

    since=0 means a new fan with nothing to catch up on, so they get the current
    game from its first ball, not every game the demo has ever played.
    """
    query = select(Ball).where(Ball.match_id == match_id, Ball.seq > since)
    if since == 0:
        query = query.where(Ball.game == await current_game_no(session, match_id))
    rows = list(await session.scalars(query.order_by(Ball.seq).limit(MAX_BALLS_PER_PAGE + 1)))
    return rows[:MAX_BALLS_PER_PAGE], len(rows) > MAX_BALLS_PER_PAGE


def ball_json(b: Ball) -> dict:
    return {
        "type": "ball",
        "seq": b.seq,
        "matchId": b.match_id,
        "game": b.game,
        "innings": b.innings,
        "battingTeam": b.batting_team,
        "over": b.over,
        "ball": b.ball,
        "batter": b.batter,
        "bowler": b.bowler,
        "runs": b.runs_bat + b.extra_runs,
        "runsBat": b.runs_bat,
        "extraType": b.extra_type,
        "extraRuns": b.extra_runs,
        "wicket": b.wicket,
        "nextStriker": b.next_striker,
        "nextNonStriker": b.next_non_striker,
        "score": {
            "runs": b.score_runs,
            "wickets": b.score_wickets,
            "overs": overs_text(b.score_legal_balls),
            "runRate": run_rate(b.score_runs, b.score_legal_balls),
        },
        "at": b.created_at.isoformat(),
    }


def innings_json(inn: Innings) -> dict:
    return {
        "battingTeam": inn.batting_team,
        "bowlingTeam": inn.bowling_team,
        "runs": inn.runs,
        "wickets": inn.wickets,
        "overs": overs_text(inn.legal_balls),
        "runRate": run_rate(inn.runs, inn.legal_balls),
        "extras": inn.extras,
        "target": inn.target,
        "complete": inn.is_complete,
        "batters": [
            {"name": p.name, "runs": p.runs, "balls": p.balls, "fours": p.fours, "sixes": p.sixes, "out": p.out,
             "strikeRate": round(p.runs * 100 / p.balls, 1) if p.balls else 0.0}
            for p in inn.batting.values()
        ],
        "bowlers": [
            {"name": p.name, "overs": overs_text(p.legal_balls), "runs": p.runs, "wickets": p.wickets,
             "economy": run_rate(p.runs, p.legal_balls)}
            for p in inn.bowling.values()
        ],
    }


def match_json(match: Match, game: Game, game_no: int, last_seq: int) -> dict:
    inn = game.current
    return {
        "id": match.id,
        "name": match.name,
        "teams": {code: TEAMS[code]["name"] for code in (match.team_a, match.team_b)},
        "maxOvers": match.max_overs,
        "status": "live",
        "game": game_no,
        "lastSeq": last_seq,
        "currentInnings": len(game.innings),
        "striker": None if inn.is_complete else inn.striker,
        "nonStriker": None if inn.is_complete else inn.non_striker,
        "innings": [innings_json(i) for i in game.innings],
        "result": game.result,
    }
