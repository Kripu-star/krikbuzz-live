"""Database tables."""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    type_annotation_map = {datetime: TIMESTAMP(timezone=True)}


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)  # always lower-case
    name: Mapped[str]
    password_hash: Mapped[str]
    role: Mapped[str] = mapped_column(server_default="fan")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (CheckConstraint("role IN ('fan', 'admin')", name="ck_users_role"),)


class Match(Base):
    __tablename__ = "matches"

    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    team_a: Mapped[str]
    team_b: Mapped[str]
    max_overs: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Ball(Base):
    """One delivery. Rows are only ever added, never changed: this is the match's history."""

    __tablename__ = "balls"

    # Primary key (match_id, seq): Postgres itself refuses a duplicate seq, and the
    # same index makes "every ball after seq N, in order" a fast range read.
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"), primary_key=True)
    seq: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)

    # The demo match loops, so seq keeps climbing while game goes 1, 2, 3...
    game: Mapped[int]
    innings: Mapped[int]
    over: Mapped[int]  # counts from 1
    ball: Mapped[int]  # 1-6; repeats after a wide or no-ball

    batter: Mapped[str]
    bowler: Mapped[str]
    runs_bat: Mapped[int]
    extra_type: Mapped[str | None]
    extra_runs: Mapped[int]
    wicket: Mapped[str | None]

    # Innings score after this ball, so a client can show it without doing any maths.
    score_runs: Mapped[int]
    score_wickets: Mapped[int]
    score_legal_balls: Mapped[int]

    # Who faces next, so a client needs no strike rules. Empty when the innings is over,
    # and on the balls bowled before these columns existed.
    batting_team: Mapped[str | None]
    next_striker: Mapped[str | None]
    next_non_striker: Mapped[str | None]

    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (
        Index("ix_balls_match_game_seq", "match_id", "game", "seq"),
        CheckConstraint("seq > 0", name="ck_balls_seq_positive"),
    )


class Prediction(Base):
    __tablename__ = "predictions"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"))
    game: Mapped[int]
    innings: Mapped[int]
    over: Mapped[int]
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    bucket: Mapped[str]
    points: Mapped[int | None]  # empty until the over ends
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (
        # One per fan per over, enforced here so that two quick taps can't both count. The
        # columns are in this order so the same index finds everyone's guess for an over.
        UniqueConstraint("match_id", "game", "innings", "over", "user_id", name="uq_predictions_one_per_over"),
        Index("ix_predictions_user_match", "user_id", "match_id"),
    )


class ChatMessage(Base):
    """Only messages that passed moderation. Blocked ones are never stored."""

    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    text: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (Index("ix_chat_messages_match_id", "match_id", "id"),)


class Commentary(Base):
    """The AI's line about one ball. Kept apart from the ball, so the AI never touches the match itself."""

    __tablename__ = "commentary"

    match_id: Mapped[str] = mapped_column(primary_key=True)
    seq: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    text: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (ForeignKeyConstraint(["match_id", "seq"], ["balls.match_id", "balls.seq"], ondelete="CASCADE"),)


class InningsSummary(Base):
    """The AI's look back at a finished innings: one sentence and three highlights."""

    __tablename__ = "innings_summaries"

    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"), primary_key=True)
    game: Mapped[int] = mapped_column(primary_key=True)
    innings: Mapped[int] = mapped_column(primary_key=True)
    batting_team: Mapped[str]
    score: Mapped[str]
    text: Mapped[str]
    highlights: Mapped[list[str]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
