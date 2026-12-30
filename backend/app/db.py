"""Tables and connection. SQLite for local work, Supabase Postgres when deployed."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Index, Integer, String, Text, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def new_id() -> str:
    return str(uuid.uuid4())


def now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True), dict: JSON}


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    title: Mapped[str] = mapped_column(String(120), default="New chat")
    summary: Mapped[str] = mapped_column(Text, default="")
    summarised_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(default=now)
    updated_at: Mapped[datetime] = mapped_column(default=now, index=True)


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (Index("ix_messages_conversation_created", "conversation_id", "created_at"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    role: Mapped[str] = mapped_column(String(10))  # user | assistant
    text: Mapped[str] = mapped_column(Text)
    extra: Mapped[dict] = mapped_column(default=dict)  # sources, jobs, profile, attachment
    question: Mapped[str] = mapped_column(Text, default="")  # assistant rows: what was asked
    question_type: Mapped[str] = mapped_column(String(40), default="")
    outcome: Mapped[str] = mapped_column(String(20), default="")  # answered | not_in_kb | check_failed | ...
    gap_topic: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = mapped_column(default=now, index=True)


class Rating(Base):
    """Human Provided feedback, one per reply."""
    __tablename__ = "ratings"
    message_id: Mapped[str] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    rating: Mapped[str] = mapped_column(String(10))  # happy | neutral | not_happy
    created_at: Mapped[datetime] = mapped_column(default=now)


class Sentiment(Base):
    """AI Evaluated sentiment, one per conversation. Kept apart from Rating on purpose."""
    __tablename__ = "sentiments"
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True)
    rating: Mapped[str] = mapped_column(String(10))
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=now)


class LLMCall(Base):
    __tablename__ = "llm_calls"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    message_id: Mapped[str | None] = mapped_column(String(36), index=True)  # the reply it paid for
    stage: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(60))
    input_tokens: Mapped[int] = mapped_column(Integer)
    cached_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    thinking_tokens: Mapped[int] = mapped_column(Integer)
    latency_ms: Mapped[int] = mapped_column(Integer)
    cost_usd: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(default=now, index=True)


class Profile(Base):
    __tablename__ = "profiles"
    user_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    data: Mapped[dict] = mapped_column(default=dict)
    updated_at: Mapped[datetime] = mapped_column(default=now, onupdate=now)


def make_engine(url: str) -> AsyncEngine:
    if url.startswith(("postgres://", "postgresql://")):
        url = "postgresql+asyncpg://" + url.split("://", 1)[1]
    parsed = make_url(url)
    if parsed.get_backend_name() != "postgresql":
        return create_async_engine(parsed)
    # Supabase's transaction pooler shares connections, so prepared statements cannot be reused.
    return create_async_engine(
        parsed.difference_update_query(["sslmode", "pgbouncer"]),
        pool_size=3, max_overflow=4, pool_pre_ping=True, pool_recycle=300,
        connect_args={"ssl": "require", "statement_cache_size": 0, "prepared_statement_cache_size": 0,
                      "prepared_statement_name_func": lambda: f"__asyncpg_{uuid.uuid4()}__"},
    )


async def create_tables(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        postgres = connection.dialect.name == "postgresql"
        if postgres:  # two cold starts at once must not both create the tables
            await connection.execute(text("SELECT pg_advisory_xact_lock(724001)"))
        existing = await connection.run_sync(lambda c: set(inspect(c).get_table_names()))
        missing = [t for t in Base.metadata.sorted_tables if t.name not in existing]
        if not missing:
            return
        await connection.run_sync(lambda c: Base.metadata.create_all(c, tables=missing))
        if postgres:
            # Supabase exposes public tables through its own API. With row-level security on and no
            # policies, that API returns nothing; only this backend's database role can read them.
            for table in missing:
                await connection.execute(text(f'ALTER TABLE "{table.name}" ENABLE ROW LEVEL SECURITY'))
