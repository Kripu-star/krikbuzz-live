import random

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import match_service
from app.models import Ball
from app.simulator import Simulator


async def bowl(simulator, session, count):
    return [await simulator.bowl(session) for _ in range(count)]


async def test_seq_has_no_gaps_across_looping_games(simulator, session):
    balls = await bowl(simulator, session, 400)
    assert [b.seq for b in balls] == list(range(1, 401))
    assert simulator.game_no >= 3
    assert (balls[0].innings, balls[0].over, balls[0].ball) == (1, 1, 1)


async def test_stored_score_matches_a_separate_count(simulator, session):
    """Add the rows up by hand, without the scoring code, and compare."""
    totals = {}
    for b in await bowl(simulator, session, 400):
        runs, wickets, legal = totals.get((b.game, b.innings), (0, 0, 0))
        runs += b.runs_bat + b.extra_runs
        wickets += b.wicket is not None
        assert (b.over, b.ball) == (legal // 6 + 1, legal % 6 + 1)
        legal += b.extra_type not in ("wide", "noball")
        totals[(b.game, b.innings)] = (runs, wickets, legal)
        assert (b.score_runs, b.score_wickets, b.score_legal_balls) == (runs, wickets, legal)


async def test_restart_continues_the_same_game(simulator, session):
    await bowl(simulator, session, 75)
    restarted = await Simulator.resume(session, random.Random(1))
    assert (restarted.game_no, restarted.last_seq) == (simulator.game_no, 75)
    assert restarted.game.innings == simulator.game.innings
    assert restarted.game.current.striker == simulator.game.current.striker
    assert (await restarted.bowl(session)).seq == 76


async def test_restart_right_after_a_game_ends(simulator, session):
    while not simulator.game.is_complete:
        await simulator.bowl(session)
    restarted = await Simulator.resume(session)
    ball = await restarted.bowl(session)
    assert (ball.game, ball.innings, ball.seq) == (2, 1, simulator.last_seq + 1)


async def test_database_refuses_a_duplicate_seq(simulator, session):
    await bowl(simulator, session, 3)
    simulator.last_seq = 1
    with pytest.raises(IntegrityError):
        await simulator.bowl(session)
    await session.rollback()


async def test_balls_since_returns_every_missed_ball_in_order(simulator, session, api):
    await bowl(simulator, session, 50)
    body = (await api.get("/api/matches/demo/balls?since=41")).json()
    assert [b["seq"] for b in body["balls"]] == list(range(42, 51))
    assert body["hasMore"] is False
    assert body["balls"][0]["type"] == "ball"
    assert (await api.get("/api/matches/demo/balls?since=50")).json()["balls"] == []


async def test_new_fan_gets_the_current_game_but_a_returning_fan_gets_everything(simulator, session, api):
    while simulator.game_no < 2:
        await simulator.bowl(session)
    first_of_game_2 = simulator.last_seq
    await bowl(simulator, session, 5)
    fresh = (await api.get("/api/matches/demo/balls")).json()["balls"]
    assert [b["seq"] for b in fresh] == list(range(first_of_game_2, first_of_game_2 + 6))
    returning = (await api.get("/api/matches/demo/balls?since=1")).json()["balls"]
    assert [b["seq"] for b in returning] == list(range(2, first_of_game_2 + 6))


async def test_a_long_catch_up_is_split_into_pages(simulator, session, api, monkeypatch):
    monkeypatch.setattr(match_service, "MAX_BALLS_PER_PAGE", 10)
    await bowl(simulator, session, 26)
    seen, more = [1], True
    while more:
        body = (await api.get(f"/api/matches/demo/balls?since={seen[-1]}")).json()
        seen += [b["seq"] for b in body["balls"]]
        more = body["hasMore"]
    assert seen == list(range(1, 27))


async def test_scorecard_adds_up(simulator, session, api):
    await bowl(simulator, session, 90)
    listed = (await api.get("/api/matches")).json()["matches"]
    card = (await api.get("/api/matches/demo")).json()
    assert listed == [card]
    assert (card["id"], card["lastSeq"], card["currentInnings"]) == ("demo", 90, len(card["innings"]))
    for inn in card["innings"]:
        assert sum(p["runs"] for p in inn["batters"]) + inn["extras"] == inn["runs"]
        assert sum(p["out"] is not None for p in inn["batters"]) == inn["wickets"]
    last = (await session.scalars(select(Ball).order_by(Ball.seq.desc()).limit(1))).one()
    assert card["innings"][-1]["runs"] == last.score_runs


async def test_match_before_its_first_ball(simulator, api):
    card = (await api.get("/api/matches/demo")).json()
    assert (card["lastSeq"], card["innings"][0]["overs"]) == (0, "0.0")


@pytest.mark.parametrize("path,status", [
    ("/api/matches/nope", 404),
    ("/api/matches/nope/balls", 404),
    ("/api/matches/demo/balls?since=-1", 422),
    ("/api/matches/demo/balls?since=abc", 422),
])
async def test_bad_requests(simulator, api, path, status):
    assert (await api.get(path)).status_code == status


async def test_each_ball_says_who_bats_next(simulator, session):
    balls = await bowl(simulator, session, 400)
    for ball, following in zip(balls, balls[1:]):
        if (ball.game, ball.innings) == (following.game, following.innings):
            assert ball.next_striker == following.batter
            assert ball.next_non_striker not in (None, following.batter)
        else:
            assert (ball.next_striker, ball.next_non_striker) == (None, None)
    assert {b.batting_team for b in balls if b.game == 1 and b.innings == 1} == {"MUM"}
    assert {b.batting_team for b in balls if b.game == 2 and b.innings == 1} == {"BLR"}
