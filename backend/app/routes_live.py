"""The WebSocket every fan keeps open: /ws?matchId=<id>&since=<last seq seen>"""

import asyncio
import json
import socket
from typing import Annotated

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from app.db import SessionLocal
from app.live import Fan, hub
from app.match_service import ball_json, balls_after, newest_seq
from app.models import Match

router = APIRouter()

# WebSocket close codes. 4000-4999 are free for apps to define.
MATCH_NOT_FOUND = 4404
TRY_AGAIN_LATER = 1013
# Shows which API copy a fan is connected to: each container has its own hostname.
SERVED_BY = [(b"x-served-by", socket.gethostname().encode())]


@router.websocket("/ws")
async def match_socket(ws: WebSocket, matchId: str = "demo", since: Annotated[int, Query(ge=0, le=2**31 - 1)] = 0):
    await ws.accept(headers=SERVED_BY)
    async with SessionLocal() as session:
        found = await session.get(Match, matchId)
    if found is None:
        await ws.close(MATCH_NOT_FOUND, "Match not found")
        return

    # Join before reading the database. The other way round, a ball bowled between
    # the read and the join would be in neither place, and the fan would miss it.
    with hub.join(matchId) as fan:
        tasks = [
            asyncio.create_task(send_feed(ws, fan, matchId, since)),
            asyncio.create_task(wait_for_disconnect(ws)),
            asyncio.create_task(fan.too_slow.wait()),
        ]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    if fan.too_slow.is_set():
        try:
            async with asyncio.timeout(2):  # a stuck connection may not even take the goodbye
                await ws.close(TRY_AGAIN_LATER, "Too slow, reconnect with your last seq")
        except (TimeoutError, RuntimeError, WebSocketDisconnect):
            pass
        return
    for task in done:
        if task.exception() and not isinstance(task.exception(), WebSocketDisconnect):
            raise task.exception()  # a real bug or database error: log it and close the socket


async def send_feed(ws: WebSocket, fan: Fan, match_id: str, since: int) -> None:
    """Missed balls first, then live ones: in order, none skipped, none repeated."""
    async with SessionLocal() as session:
        # A since from the future (say, after a database reset) would hide every new ball.
        last_sent = min(since, await newest_seq(session, match_id))
    last_sent = await replay(ws, match_id, last_sent)

    while True:
        message = await fan.queue.get()
        if message.seq is None:  # not a ball, so it has no place in the order
            await ws.send_text(message.text)
            continue
        if message.seq > last_sent + 1:  # we missed an announcement: get those balls from the database
            last_sent = await replay(ws, match_id, last_sent)
        if message.seq > last_sent:  # otherwise the replay already sent it
            await ws.send_text(message.text)
            last_sent = message.seq


async def replay(ws: WebSocket, match_id: str, last_sent: int) -> int:
    """Send every stored ball after last_sent. Returns the last seq sent."""
    has_more = True
    while has_more:
        # Close the session before sending, so a slow fan can't hold a database connection.
        async with SessionLocal() as session:
            balls, has_more = await balls_after(session, match_id, last_sent)
        for ball in balls:
            await ws.send_text(json.dumps(ball_json(ball)))
            last_sent = ball.seq
    return last_sent


async def wait_for_disconnect(ws: WebSocket) -> None:
    """Fans don't send anything here, but reading is how we notice that they left."""
    while (await ws.receive())["type"] != "websocket.disconnect":
        pass
