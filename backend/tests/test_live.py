"""The live feed, tested over real WebSocket connections."""

import asyncio
import json
import socket

import pytest
import uvicorn
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from app import live, match_service, routes_live
from app.live import Fan, Hub, hub
from app.main import app
from app.match_service import ball_json


@pytest.fixture
async def url():
    """A real server on a free port. lifespan is off, so no Redis: tests call the hub directly."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_level="warning"))
    task = asyncio.create_task(server.serve([sock]))
    while not server.started:
        await asyncio.sleep(0.01)
    yield f"ws://127.0.0.1:{sock.getsockname()[1]}/ws"
    server.should_exit = True
    await task


def announce(ball):
    hub.broadcast("demo", json.dumps(ball_json(ball)))


async def bowl(simulator, session, count, live=True):
    for _ in range(count):
        ball = await simulator.bowl(session)
        if live:
            announce(ball)


async def read(ws, count):
    async with asyncio.timeout(5):
        return [json.loads(await ws.recv())["seq"] for _ in range(count)]


async def assert_silent(ws):
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.2):
            await ws.recv()


async def test_reconnecting_fan_gets_missed_balls_then_live_ones(simulator, session, url):
    await bowl(simulator, session, 45)
    async with connect(f"{url}?matchId=demo&since=41") as ws:
        assert await read(ws, 4) == [42, 43, 44, 45]
        await bowl(simulator, session, 3)
        assert await read(ws, 3) == [46, 47, 48]
        await assert_silent(ws)


async def test_new_fan_gets_the_current_game(simulator, session, url):
    await bowl(simulator, session, 10)
    async with connect(f"{url}?matchId=demo") as ws:
        first = json.loads(await ws.recv())
        assert (first["type"], first["seq"]) == ("ball", 1)
        assert await read(ws, 9) == list(range(2, 11))


async def test_ball_bowled_during_the_replay_is_sent_once(simulator, session, url, monkeypatch):
    """The race: a ball is saved and announced just before, and another just after, we read the missed ones."""
    await bowl(simulator, session, 45)
    real, calls = routes_live.balls_after, 0

    async def busy_balls_after(*args):
        nonlocal calls
        calls += 1
        if calls == 1:
            await bowl(simulator, session, 1)  # 46: in the queue AND in the replay
        result = await real(*args)
        if calls == 1:
            await bowl(simulator, session, 1)  # 47: in the queue only
        return result

    monkeypatch.setattr(routes_live, "balls_after", busy_balls_after)
    async with connect(f"{url}?matchId=demo&since=41") as ws:
        assert await read(ws, 6) == [42, 43, 44, 45, 46, 47]
        await bowl(simulator, session, 1)
        assert await read(ws, 1) == [48]
        await assert_silent(ws)


async def test_balls_announced_while_redis_was_down_are_filled_in(simulator, session, url):
    await bowl(simulator, session, 5)
    async with connect(f"{url}?matchId=demo&since=5") as ws:
        await bowl(simulator, session, 1)
        assert await read(ws, 1) == [6]
        await bowl(simulator, session, 3, live=False)  # 7, 8, 9 saved but never announced
        await bowl(simulator, session, 1)
        assert await read(ws, 4) == [7, 8, 9, 10]


async def test_long_replay_is_paged_without_gaps(simulator, session, url, monkeypatch):
    monkeypatch.setattr(match_service, "MAX_BALLS_PER_PAGE", 10)
    await bowl(simulator, session, 35)
    async with connect(f"{url}?matchId=demo&since=1") as ws:
        assert await read(ws, 34) == list(range(2, 36))


async def test_since_from_the_future_still_gets_live_balls(simulator, session, url):
    await bowl(simulator, session, 5)
    async with connect(f"{url}?matchId=demo&since=999999") as ws:
        await assert_silent(ws)
        await bowl(simulator, session, 1)
        assert await read(ws, 1) == [6]


async def test_fifty_fans_all_get_every_ball(simulator, session, url):
    fans = [await connect(f"{url}?matchId=demo") for _ in range(50)]
    await bowl(simulator, session, 5)
    assert await asyncio.gather(*(read(ws, 5) for ws in fans)) == [[1, 2, 3, 4, 5]] * 50
    await asyncio.gather(*(ws.close() for ws in fans))
    async with asyncio.timeout(2):
        while hub.rooms:  # nobody is left behind in memory
            await asyncio.sleep(0.01)


async def test_messages_without_a_seq_are_passed_on(simulator, session, url):
    async with connect(f"{url}?matchId=demo") as ws:
        await bowl(simulator, session, 1)
        await read(ws, 1)
        hub.broadcast("demo", '{"type": "chat", "text": "hi"}')
        assert json.loads(await ws.recv()) == {"type": "chat", "text": "hi"}


async def test_unknown_match_is_refused(simulator, url):
    async with connect(f"{url}?matchId=nope") as ws:
        with pytest.raises(ConnectionClosed):
            await ws.recv()
        assert ws.close_code == 4404


async def test_slow_fan_is_dropped_and_the_others_are_not(monkeypatch):
    monkeypatch.setattr(live, "FAN_QUEUE_SIZE", 3)
    test_hub = Hub()
    with test_hub.join("demo") as slow, test_hub.join("demo") as fast:
        received = []
        for seq in range(1, 6):
            test_hub.broadcast("demo", json.dumps({"type": "ball", "seq": seq}))
            received.append(fast.queue.get_nowait().seq)  # keeps up; `slow` never reads
        assert received == [1, 2, 3, 4, 5]
        assert slow.too_slow.is_set() and not fast.too_slow.is_set()
        assert slow.queue.qsize() == 3  # memory stays limited


async def test_connection_is_closed_when_the_fan_is_too_slow(simulator, session, url):
    async with connect(f"{url}?matchId=demo") as ws:
        await bowl(simulator, session, 1)
        await read(ws, 1)
        fan: Fan = next(iter(hub.rooms["demo"]))
        fan.too_slow.set()
        with pytest.raises(ConnectionClosed):
            await ws.recv()
        assert ws.close_code == 1013
