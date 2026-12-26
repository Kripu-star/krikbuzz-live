"""Sign up, log in, and "who am I"."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AfterValidator, BaseModel, Field, StringConstraints
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import CurrentUser
from app.db import get_session
from app.live import get_redis
from app.models import User
from app.rate_limit import allow
from app.security import create_token, hash_password, password_matches

router = APIRouter(prefix="/api/auth", tags=["auth"])
Session = Annotated[AsyncSession, Depends(get_session)]


def fits_bcrypt(password: str) -> str:
    if len(password.encode()) > 72:
        raise ValueError("Password is too long (72 bytes at most)")  # bcrypt can't use more than that
    return password


# Lower-cased, so Asha@x.com and asha@x.com are one account
Email = Annotated[str, StringConstraints(
    strip_whitespace=True, to_lower=True, max_length=254, pattern=r"^[^@\s\x00-\x1f]+@[^@\s\x00-\x1f]+\.[^@\s\x00-\x1f]+$"
)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50, pattern=r"^[^\x00-\x1f]+$")]
NewPassword = Annotated[str, Field(min_length=8), AfterValidator(fits_bcrypt)]


class SignupBody(BaseModel):
    """There is no role here, so nobody can sign up as an admin."""

    email: Email
    password: NewPassword
    name: Name


class LoginBody(BaseModel):
    email: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=254)]
    password: Annotated[str, Field(max_length=200)]


def user_json(user: User) -> dict:
    return {"id": user.id, "email": user.email, "name": user.name, "role": user.role}


def logged_in(user: User) -> dict:
    return {"token": create_token(user.id), "user": user_json(user)}


@router.post("/signup", status_code=201)
async def signup(body: SignupBody, session: Session) -> dict:
    user = User(email=body.email, name=body.name, password_hash=await hash_password(body.password))
    session.add(user)
    try:
        await session.commit()
    except IntegrityError:  # the database decides, so two sign-ups at the same instant can't both win
        raise HTTPException(409, "That email already has an account") from None
    return logged_in(user)


# The hash of a random password that was thrown away, so nothing matches it. See login().
NOBODY = "$2b$12$Izd6SFCyjJFLC852lJY0nOMOcu1yA.H4uyCXfJ6uDDUlY3ggxKOkW"


LOGIN_TRIES, LOGIN_SECONDS = 10, 300


@router.post("/login")
async def login(body: LoginBody, request: Request, session: Session, redis: Annotated[Redis, Depends(get_redis)]) -> dict:
    # Counted per address and email together, so guessing gets slow, but nobody can lock
    # someone else out by typing their email. If Redis is down, logging in still works.
    tries = f"login-limit:{request.client.host}:{body.email}"
    try:
        if not await allow(redis, tries, LOGIN_TRIES, LOGIN_SECONDS):
            raise HTTPException(429, "Too many tries. Wait a few minutes.", headers={"Retry-After": str(LOGIN_SECONDS)})
    except RedisError:
        pass

    user = await session.scalar(select(User).where(User.email == body.email))
    # Do the slow check even when the email is unknown, and give one answer for both
    # mistakes. Otherwise the reply, or how fast it comes, reveals who has an account.
    correct = len(body.password.encode()) <= 72 and await password_matches(
        body.password, user.password_hash if user else NOBODY
    )
    if user is None or not correct:
        raise HTTPException(401, "Wrong email or password")
    try:
        await redis.delete(tries)
    except RedisError:
        pass
    return logged_in(user)


@router.get("/me")
async def me(user: CurrentUser) -> dict:
    return {"user": user_json(user)}
