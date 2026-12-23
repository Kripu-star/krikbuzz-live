"""Password hashing and login tokens."""

import asyncio
import os
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

JWT_SECRET = os.environ["JWT_SECRET"]
if len(JWT_SECRET) < 32:
    raise RuntimeError("JWT_SECRET must be at least 32 characters: anyone who guesses it can log in as anyone")
TOKEN_LIFETIME = timedelta(days=7)

# bcrypt is slow on purpose (about 0.2 s), so stolen hashes are hard to crack. It runs
# in a thread, because on the event loop it would hold up the live feed for every fan.


async def hash_password(password: str) -> str:
    return (await asyncio.to_thread(bcrypt.hashpw, password.encode(), bcrypt.gensalt())).decode()


async def password_matches(password: str, password_hash: str) -> bool:
    return await asyncio.to_thread(bcrypt.checkpw, password.encode(), password_hash.encode())


def create_token(user_id: int) -> str:
    # Only says who the user is, not their role: the role is read from the database
    # on every request, so taking admin away works at once.
    return jwt.encode({"sub": str(user_id), "exp": datetime.now(UTC) + TOKEN_LIFETIME}, JWT_SECRET, "HS256")


def read_token(token: str) -> int | None:
    """The user id, or None if the token is forged, damaged or expired."""
    try:
        claims = jwt.decode(token, JWT_SECRET, algorithms=["HS256"], options={"require": ["exp", "sub"]})
        return int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError):
        return None
