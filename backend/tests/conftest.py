import random

import fakeredis
import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.db import SessionLocal
from app.live import get_redis
from app.main import app
from app.simulator import Simulator


@pytest.fixture(scope="session")
def migrated():
    """Build the tables with the real migrations, so those are tested too."""
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture
async def session(migrated):
    """A database session. Every test starts with empty tables."""
    async with SessionLocal() as s:
        await s.execute(text("TRUNCATE matches, users CASCADE"))
        await s.commit()
        yield s


@pytest.fixture
async def simulator(session):
    return await Simulator.resume(session, random.Random(7))  # fixed seed: same match every run


@pytest.fixture
async def redis():
    """An in-memory stand-in for Redis that starts empty."""
    fake = fakeredis.FakeAsyncRedis(decode_responses=True)
    app.dependency_overrides[get_redis] = lambda: fake
    yield fake
    app.dependency_overrides.clear()


@pytest.fixture
async def api(redis):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
