"""Krikbuzz Live API entry point."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.live import announce_viewers, relay_from_redis
from app.routes_ai import router as ai_router
from app.routes_auth import router as auth_router
from app.routes_chat import router as chat_router
from app.routes_live import router as live_router
from app.routes_matches import router as matches_router
from app.routes_predictions import router as predictions_router


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Listen to Redis from startup to shutdown, and tell it which matches have viewers."""
    tasks = [asyncio.create_task(relay_from_redis()), asyncio.create_task(announce_viewers())]
    yield
    for task in tasks:
        task.cancel()


app = FastAPI(title="Krikbuzz Live", lifespan=lifespan)
app.include_router(auth_router)
app.include_router(matches_router)
app.include_router(predictions_router)
app.include_router(chat_router)
app.include_router(ai_router)
app.include_router(live_router)


@app.get("/api/health")
async def health() -> dict:
    # Contract from the brief: exactly {"status": "ok"}
    return {"status": "ok"}
