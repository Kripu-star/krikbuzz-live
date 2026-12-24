import asyncio

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Ball, Prediction, User
from app.predictions import AlreadyPredicted, OverLocked, bucket_for, leaderboard, points_for, save_prediction
from app.scoring import Delivery
from app.security import create_token
from app import simulator as simulator_module

URL = "/api/matches/demo"


async def new_fans(session, count):
    fans = [User(email=f"fan{i}@example.com", name=f"Fan {i}", password_hash="x") for i in range(1, count + 1)]
    session.add_all(fans)
    await session.commit()
    return fans


def login(user):
    return {"Authorization": f"Bearer {create_token(user.id)}"}


async def predict(api, user, over, bucket="6-10", innings=1):
    return await api.post(f"{URL}/predictions", headers=login(user), json={"innings": innings, "over": over, "bucket": bucket})


@pytest.fixture
def bowl(simulator, session, monkeypatch):
    """Bowl exactly these deliveries instead of random ones."""

    async def bowl(*deliveries):
        for d in deliveries:
            monkeypatch.setattr(simulator_module, "next_delivery", lambda game, rng, d=d: d)
            await simulator.bowl(session)
        return simulator.over_result

    return bowl


DOT, ONE, SIX, OUT = Delivery(), Delivery(runs_bat=1), Delivery(runs_bat=6), Delivery(wicket="bowled")
WIDE = Delivery(extra_type="wide", extra_runs=1)


@pytest.mark.parametrize("runs,bucket", [(0, "0-5"), (5, "0-5"), (6, "6-10"), (10, "6-10"), (11, "11+"), (36, "11+")])
def test_bucket_edges(runs, bucket):
    assert bucket_for(runs) == bucket


@pytest.mark.parametrize("guess,actual,points", [
    ("0-5", "0-5", 10), ("0-5", "6-10", 3), ("0-5", "11+", 0),
    ("6-10", "0-5", 3), ("6-10", "11+", 3), ("11+", "0-5", 0), ("11+", "11+", 10),
])
def test_points(guess, actual, points):
    assert points_for(guess, actual) == points


async def test_scored_when_the_over_ends_with_extras_counted(session, api, bowl):
    low, middle, high = await new_fans(session, 3)
    await bowl(DOT)
    for fan, bucket in ((low, "0-5"), (middle, "6-10"), (high, "11+")):
        assert (await predict(api, fan, 2, bucket)).status_code == 201
    await bowl(*[DOT] * 5)
    assert await bowl(ONE, WIDE, ONE, ONE, ONE, ONE) is None  # 6 runs, but the wide means one ball is left
    assert (await api.get(f"{URL}/leaderboard")).json() == {"leaderboard": []}

    result = await bowl(DOT)
    assert (result["over"], result["runs"], result["bucket"]) == (2, 6, "6-10")
    board = (await api.get(f"{URL}/leaderboard")).json()["leaderboard"]
    assert [(r["rank"], r["name"], r["points"], r["correct"]) for r in board] == [
        (1, "Fan 2", 10, 1), (2, "Fan 1", 3, 0), (2, "Fan 3", 3, 0),
    ]
    assert "example.com" not in str(board)
    mine = (await api.get(f"{URL}/predictions", headers=login(middle))).json()
    assert mine["totalPoints"] == 10
    assert mine["predictions"] == [{"game": 1, "innings": 1, "over": 2, "bucket": "6-10", "points": 10}]


async def test_locked_from_the_first_ball_even_a_wide(session, api, bowl):
    one, two = await new_fans(session, 2)
    await bowl(*[DOT] * 6)
    assert (await predict(api, one, 2)).status_code == 201  # over 1 is done, over 2 hasn't begun
    await bowl(WIDE)
    late = await predict(api, two, 2)
    assert late.status_code == 409 and "already started" in late.json()["detail"]
    assert (await predict(api, two, 1)).status_code == 409


async def test_one_prediction_per_fan_per_over(session, api, bowl):
    [fan] = await new_fans(session, 1)
    await bowl(DOT)
    replies = await asyncio.gather(*(predict(api, fan, 2, b) for b in ("0-5", "6-10", "11+", "0-5")))
    assert sorted(r.status_code for r in replies) == [201, 409, 409, 409]
    assert (await predict(api, fan, 3)).status_code == 201


async def test_innings_that_ends_early_scores_its_last_over_and_locks_the_rest(session, api, bowl):
    [fan] = await new_fans(session, 1)
    await bowl(*[OUT] * 5)
    assert (await predict(api, fan, 2, "0-5")).status_code == 201
    assert (await predict(api, fan, 5)).status_code == 201
    await bowl(OUT)
    result = await bowl(OUT, SIX, OUT, OUT, OUT)  # tenth wicket on the fifth ball of over 2
    assert (result["over"], result["runs"]) == (2, 6)
    assert (await predict(api, fan, 1, innings=2)).status_code == 201
    await bowl(DOT)
    assert (await predict(api, fan, 6)).status_code == 409  # innings 1 is finished
    mine = (await api.get(f"{URL}/predictions", headers=login(fan))).json()
    assert [(p["innings"], p["over"], p["points"]) for p in mine["predictions"]] == [(1, 2, 3), (1, 5, None), (2, 1, None)]


async def test_points_carry_over_to_the_next_game_but_predictions_start_fresh(simulator, session, api):
    [fan] = await new_fans(session, 1)
    await simulator.bowl(session)
    await predict(api, fan, 2)
    while simulator.game_no == 1:
        await simulator.bowl(session)
    mine = (await api.get(f"{URL}/predictions", headers=login(fan))).json()
    assert (mine["game"], mine["predictions"]) == (2, [])
    assert mine["totalPoints"] in (3, 10)
    assert (await predict(api, fan, 2)).status_code == 201


@pytest.mark.parametrize("body,status", [
    ({"innings": 1, "over": 11, "bucket": "0-5"}, 422), ({"innings": 3, "over": 2, "bucket": "0-5"}, 422),
    ({"innings": 1, "over": 0, "bucket": "0-5"}, 422), ({"innings": 1, "over": 2, "bucket": "7-9"}, 422),
    ({"innings": 1, "over": 2}, 422),
])
async def test_bad_predictions(simulator, session, api, body, status):
    [fan] = await new_fans(session, 1)
    assert (await api.post(f"{URL}/predictions", headers=login(fan), json=body)).status_code == status
    assert (await api.post(f"{URL}/predictions", json=body)).status_code == 401
    assert (await api.post("/api/matches/nope/predictions", headers=login(fan), json=body | {"over": 2, "innings": 1, "bucket": "0-5"})).status_code == 404


async def test_a_ball_waits_for_a_prediction_that_is_half_saved(simulator, session):
    """The exact race: the over's first ball arrives between a prediction's check and its commit."""
    [fan] = await new_fans(session, 1)
    async with SessionLocal() as other:
        commit = other.commit
        bowling = None

        async def slow_commit():
            nonlocal bowling
            bowling = asyncio.create_task(simulator.bowl(session))
            await asyncio.sleep(0.3)
            assert not bowling.done()  # held back by our lock
            await commit()

        other.commit = slow_commit
        prediction = await save_prediction(other, "demo", fan.id, 1, 1, "0-5")
        ball = await bowling
    async with SessionLocal() as fresh:
        saved = await fresh.scalar(select(Prediction).where(Prediction.id == prediction.id))
        assert saved.created_at <= (await fresh.get(Ball, ("demo", ball.seq))).created_at


async def test_rush_at_the_start_of_an_over(simulator, session):
    """Forty fans predict while balls are being bowled. Nobody saved is late, and nobody is lost."""
    fans = await new_fans(session, 40)

    async def one_fan(i, fan):
        while simulator.game.current.legal_balls < i * 12 // len(fans):  # spread over both overs
            await asyncio.sleep(0.001)
        async with SessionLocal() as own:
            try:
                await save_prediction(own, "demo", fan.id, 1, 2, "6-10")
                return "saved"
            except (OverLocked, AlreadyPredicted) as refused:
                return type(refused).__name__

    async def bowl_two_overs():
        while simulator.game.current.legal_balls < 12:
            await simulator.bowl(session)
            await asyncio.sleep(0.005)

    results, _ = await asyncio.gather(asyncio.gather(*(one_fan(i, f) for i, f in enumerate(fans))), bowl_two_overs())
    assert set(results) == {"saved", "OverLocked"}  # some made it, some were too late
    async with SessionLocal() as fresh:
        points = (await fresh.scalars(select(Prediction.points))).all()
        assert len(points) == results.count("saved") and None not in points and len(set(points)) == 1
        assert len(await leaderboard(fresh, "demo")) == 10
