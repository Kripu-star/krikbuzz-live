import asyncio
import time
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from sqlalchemy import select, update

from app import seed
from app.live import simulate_key
from app.models import User
from app.security import JWT_SECRET
from app.simulator import wait_for_next_ball

ASHA = {"email": "asha@example.com", "password": "cover-drive", "name": "Asha"}


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


async def signup(api, **changes):
    return await api.post("/api/auth/signup", json=ASHA | changes)


async def make_admin(session, email=ASHA["email"], role="admin"):
    await session.execute(update(User).where(User.email == email).values(role=role))
    await session.commit()


async def test_signup_then_login_then_me(session, api):
    res = await signup(api)
    assert res.status_code == 201
    user = res.json()["user"]
    assert (user["email"], user["name"], user["role"]) == ("asha@example.com", "Asha", "fan")

    res = await api.post("/api/auth/login", json={"email": " Asha@Example.com ", "password": "cover-drive"})
    assert res.status_code == 200
    assert res.json()["user"] == user
    me = await api.get("/api/auth/me", headers=bearer(res.json()["token"]))
    assert me.json() == {"user": user}


async def test_password_is_stored_as_a_hash_and_never_sent_back(session, api):
    res = await signup(api)
    stored = await session.scalar(select(User.password_hash))
    assert stored.startswith("$2b$12$") and "cover-drive" not in stored
    assert "password" not in res.text


async def test_nobody_can_sign_up_as_admin(session, api):
    assert (await signup(api, role="admin")).json()["user"]["role"] == "fan"


async def test_same_email_twice_even_at_the_same_moment(session, api):
    results = await asyncio.gather(*(signup(api, email=e) for e in ("asha@example.com", "ASHA@example.com")))
    assert sorted(r.status_code for r in results) == [201, 409]


@pytest.mark.parametrize("changes", [
    {"email": "not-an-email"}, {"email": "a\x00b@example.com"}, {"password": "short"},
    {"password": "x" * 73}, {"password": "प" * 30}, {"name": "   "}, {"name": "x" * 51},
])
async def test_bad_signup_is_refused(session, api, changes):
    assert (await signup(api, **changes)).status_code == 422


async def test_wrong_password_and_unknown_email_look_the_same(session, api):
    await signup(api)
    replies, times = [], []
    for email in ("asha@example.com", "nobody@example.com"):
        start = time.perf_counter()
        replies.append(await api.post("/api/auth/login", json={"email": email, "password": "wrong-one"}))
        times.append(time.perf_counter() - start)
    assert [r.status_code for r in replies] == [401, 401]
    assert replies[0].json() == replies[1].json()
    assert min(times) > max(times) / 3  # neither one skips the slow check


def make_token(secret=JWT_SECRET, algorithm="HS256", **claims):
    return jwt.encode({"sub": "1", "exp": datetime.now(UTC) + timedelta(hours=1)} | claims, secret, algorithm)


async def test_bad_tokens_are_refused(session, api):
    user_id = str((await signup(api)).json()["user"]["id"])
    assert (await api.get("/api/auth/me", headers=bearer(make_token(sub=user_id)))).status_code == 200
    bad = [
        make_token(sub=user_id, secret="someone-elses-secret-0123456789-0123"),
        make_token(sub=user_id, exp=datetime.now(UTC) - timedelta(seconds=1)),
        make_token(sub=user_id, secret="", algorithm="none"),
        make_token(sub="999999"),
        "nonsense",
    ]
    for token in bad:
        assert (await api.get("/api/auth/me", headers=bearer(token))).status_code == 401
    assert (await api.get("/api/auth/me")).status_code == 401


async def test_simulate_is_for_admins_only(simulator, session, api, redis):
    url = "/api/matches/demo/simulate"
    headers = bearer((await signup(api)).json()["token"])
    assert (await api.post(url)).status_code == 401
    assert (await api.post(url, headers=headers)).status_code == 403
    assert await redis.llen(simulate_key("demo")) == 0

    await make_admin(session)  # same token: the role comes from the database, not the token
    res = await api.post(url, headers=headers, json={"balls": 3})
    assert (res.status_code, res.json()) == (202, {"matchId": "demo", "ballsRequested": 3})
    assert await redis.llen(simulate_key("demo")) == 3
    assert (await api.post(url, headers=headers)).json()["ballsRequested"] == 1
    assert (await api.post(url, headers=headers, json={"balls": 1000})).status_code == 422
    assert (await api.post("/api/matches/nope/simulate", headers=headers)).status_code == 404

    await make_admin(session, role="fan")
    assert (await api.post(url, headers=headers)).status_code == 403


async def test_simulator_bowls_early_when_asked(redis):
    clock = asyncio.get_running_loop()
    await redis.rpush(simulate_key("demo"), "ball")
    start = clock.time()
    assert await wait_for_next_ball(redis, "demo", 1) is True
    assert clock.time() - start < 0.3
    start = clock.time()
    assert await wait_for_next_ball(redis, "demo", 0.5) is False
    assert 0.45 < clock.time() - start < 0.8


async def test_seeded_logins_work_and_seeding_twice_is_safe(session, api, monkeypatch):
    monkeypatch.setenv("TEST_ADMIN_PASSWORD", "admin-pass-1")
    monkeypatch.setenv("TEST_FAN_PASSWORD", "fan-pass-1")
    await seed.main()
    await seed.main()
    for name, role in (("admin", "admin"), ("fan", "fan")):
        res = await api.post("/api/auth/login", json={"email": f"{name}@krikbuzz.test", "password": f"{name}-pass-1"})
        assert res.json()["user"]["role"] == role
