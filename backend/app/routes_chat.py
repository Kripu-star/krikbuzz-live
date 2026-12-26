"""Fan chat: post a message, and read the recent ones. New messages arrive over the WebSocket."""

import logging
import unicodedata
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AfterValidator, BaseModel, StringConstraints
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import select

from app.auth import CurrentUser
from app.live import get_redis, publish
from app.models import ChatMessage, User
from app.moderation import is_allowed
from app.rate_limit import allow
from app.routes_matches import CurrentMatch, Session

log = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api/matches/{match_id}/chat", tags=["chat"])

MESSAGES, SECONDS = 5, 10
RECENT = 50


DIRECTION_TRICKS = dict.fromkeys(map(ord, "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"))


def one_line(text: str) -> str:
    # Characters that reverse the text direction can make a message read differently from what it says
    text = " ".join(text.translate(DIRECTION_TRICKS).split())
    kinds = {unicodedata.category(c) for c in text}
    if "Cc" in kinds or not kinds - {"Cf", "Zs"}:  # control characters, or nothing you can see
        raise ValueError("Write a message first")
    return text


class ChatBody(BaseModel):
    text: Annotated[str, StringConstraints(max_length=300), AfterValidator(one_line)]


def chat_json(message: ChatMessage, name: str) -> dict:
    return {
        "type": "chat", "id": message.id, "matchId": message.match_id, "userId": message.user_id,
        "name": name, "text": message.text, "at": message.created_at.isoformat(),
    }


@router.post("", status_code=201)
async def post_message(
    user: CurrentUser, match: CurrentMatch, session: Session, redis: Annotated[Redis, Depends(get_redis)], body: ChatBody
) -> dict:
    try:
        allowed = await allow(redis, f"chat-limit:{match.id}:{user.id}", MESSAGES, SECONDS)
    except RedisError:
        raise HTTPException(503, "Chat is taking a short break. Try again soon.") from None
    if not allowed:
        raise HTTPException(
            429, f"Slow down: {MESSAGES} messages every {SECONDS} seconds", headers={"Retry-After": str(SECONDS)}
        )

    await session.commit()  # hand the database connection back: the AI may take a few seconds
    if not await is_allowed(redis, body.text):
        raise HTTPException(422, "That message breaks the chat rules, so it wasn't posted")

    message = ChatMessage(match_id=match.id, user_id=user.id, text=body.text)
    session.add(message)
    await session.commit()
    result = chat_json(message, user.name)
    try:
        await publish(redis, match.id, result)
    except RedisError as error:
        log.warning("chat message %s saved but not announced: %s", message.id, error)
    return {"message": result}


@router.get("")
async def recent_messages(match: CurrentMatch, session: Session) -> dict:
    rows = await session.execute(
        select(ChatMessage, User.name).join(User)
        .where(ChatMessage.match_id == match.id)
        .order_by(ChatMessage.id.desc()).limit(RECENT)
    )
    return {"messages": [chat_json(message, name) for message, name in reversed(rows.all())]}
