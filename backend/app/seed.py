"""Creates the two test logins listed in the README. Run with `python -m app.seed`.

Safe to run on every deploy: it also resets their passwords and roles to what .env says.
"""

import asyncio
import os

from sqlalchemy.dialects.postgresql import insert

from app.db import SessionLocal
from app.models import User
from app.security import hash_password

TEST_USERS = [
    ("admin@krikbuzz.test", "Demo Admin", "admin", "TEST_ADMIN_PASSWORD"),
    ("fan@krikbuzz.test", "Demo Fan", "fan", "TEST_FAN_PASSWORD"),
]


async def main() -> None:
    async with SessionLocal() as session:
        for email, name, role, password_variable in TEST_USERS:
            values = {"name": name, "role": role, "password_hash": await hash_password(os.environ[password_variable])}
            await session.execute(
                insert(User).values(email=email, **values).on_conflict_do_update(index_elements=["email"], set_=values)
            )
        await session.commit()


if __name__ == "__main__":
    asyncio.run(main())
