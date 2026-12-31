"""Every read and write the chat needs. Functions that touch a chat always check who owns it."""
import json
import re
from datetime import timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from .db import Conversation, LLMCall, Message, Profile, Rating, Sentiment, now
from .llm import Usage

RECENT_MESSAGES = 10
QUOTE_LENGTH = 500


def iso(value) -> str:
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()


def short_date(value) -> str:
    local = (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).astimezone(ZoneInfo("Asia/Kolkata"))
    return f"{local.day} {local:%b}"


def usage_totals(calls: list[LLMCall]) -> dict:
    """Totals plus one line per stage, for a single reply or a whole chat."""
    stages: dict[str, dict] = {}
    for c in calls:
        s = stages.setdefault(c.stage, {"stage": c.stage, "model": c.model, "calls": 0, "input": 0, "cached": 0, "output": 0, "cost": 0.0})
        s["calls"] += 1
        s["input"] += c.input_tokens
        s["cached"] += c.cached_tokens
        s["output"] += c.output_tokens + c.thinking_tokens
        s["cost"] += c.cost_usd
    return {"input": sum(s["input"] for s in stages.values()), "output": sum(s["output"] for s in stages.values()),
            "cached": sum(s["cached"] for s in stages.values()), "cost": sum(s["cost"] for s in stages.values()),
            "stages": list(stages.values())}


def message_view(m: Message, calls: list[LLMCall], rating: str | None) -> dict:
    view = {"id": m.id, "role": m.role, "text": m.text, "created_at": iso(m.created_at), **(m.extra or {})}
    if m.role == "assistant":
        view |= {"outcome": m.outcome, "question_type": m.question_type, "rating": rating, "usage": usage_totals(calls)}
    return view


class Store:
    def __init__(self, engine: AsyncEngine):
        self.session = async_sessionmaker(engine, expire_on_commit=False)

    async def list_conversations(self, user_id: str) -> list[dict]:
        async with self.session() as s:
            rows = await s.scalars(select(Conversation).where(Conversation.user_id == user_id)
                                   .order_by(Conversation.updated_at.desc()).limit(100))
            return [{"id": c.id, "title": c.title, "updated_at": iso(c.updated_at)} for c in rows]

    async def owned(self, conversation_id: str, user_id: str) -> Conversation | None:
        async with self.session() as s:
            c = await s.get(Conversation, conversation_id)
            return c if c and c.user_id == user_id else None

    async def create_conversation(self, user_id: str, title: str) -> Conversation:
        async with self.session.begin() as s:
            c = Conversation(user_id=user_id, title=title)
            s.add(c)
            return c

    async def messages(self, conversation_id: str) -> list[dict]:
        return (await self.messages_and_usage(conversation_id))[0]

    async def messages_and_usage(self, conversation_id: str) -> tuple[list[dict], dict]:
        async with self.session() as s:
            messages = list(await s.scalars(select(Message).where(Message.conversation_id == conversation_id).order_by(Message.created_at)))
            calls = list(await s.scalars(select(LLMCall).where(LLMCall.conversation_id == conversation_id)))
            ratings = {r.message_id: r.rating for r in await s.scalars(select(Rating).where(Rating.conversation_id == conversation_id))}
        by_message: dict[str | None, list[LLMCall]] = {}
        for c in calls:
            by_message.setdefault(c.message_id, []).append(c)
        return [message_view(m, by_message.get(m.id, []), ratings.get(m.id)) for m in messages], usage_totals(calls)

    async def conversation_usage(self, conversation_id: str) -> dict:
        async with self.session() as s:
            return usage_totals(list(await s.scalars(select(LLMCall).where(LLMCall.conversation_id == conversation_id))))

    async def load_memory(self, conversation: Conversation) -> dict:
        """The three kinds of memory: recent messages, running summary and saved profile."""
        async with self.session() as s:
            recent = list(await s.scalars(select(Message).where(Message.conversation_id == conversation.id)
                                          .order_by(Message.created_at.desc()).limit(RECENT_MESSAGES)))[::-1]
            profile = await s.get(Profile, conversation.user_id)
            shown = await s.scalar(select(Message).where(Message.user_id == conversation.user_id, Message.outcome == "jobs_shown")
                                   .order_by(Message.created_at.desc()).limit(1))
        jobs = (shown.extra or {}).get("jobs", []) if shown else []
        return {"history": [{"role": m.role, "text": self._with_jobs(m), "sent_resume": "attachment" in (m.extra or {})} for m in recent],
                "summary": conversation.summary, "profile": profile.data if profile else {},
                "profile_date": short_date(profile.updated_at) if profile else "",
                "last_jobs": [{"rank": i, "match_percent": j.get("match")} | {k: j.get(k) for k in ("title", "company", "location", "matched", "gaps", "fit")}
                              for i, j in enumerate(jobs, start=1)]}

    @staticmethod
    def _with_jobs(m: Message) -> str:
        titles = [f"{j['title']} at {j['company']}" for j in (m.extra or {}).get("jobs") or []]
        quoted = (m.extra or {}).get("reply_to")
        return ((f"[Replying to: \"{quoted['text'][:200]}\"] " if quoted else "") + m.text
                + (f" [Jobs shown: {'; '.join(titles)}]" if titles else ""))

    async def quoted(self, conversation_id: str, message_id: str, part: str) -> dict | None:
        """The earlier message a user replies to. `part` is the piece they selected, kept only if the message contains it."""
        async with self.session() as s:
            m = await s.get(Message, message_id)
        if not m or m.conversation_id != conversation_id:
            return None
        shown = m.text + json.dumps((m.extra or {}).get("jobs") or "", ensure_ascii=False)
        letters = lambda text: re.sub(r"[\W_]+", "", text).lower()  # the page shows markdown as formatting
        text = part.strip() if letters(part) and letters(part) in letters(shown) else m.text.replace("**", "")
        return {"id": m.id, "role": m.role, "text": (text or (m.extra or {}).get("attachment", {}).get("name", "Resume"))[:QUOTE_LENGTH]}

    async def add_user_message(self, c: Conversation, text: str, attachment: dict | None, reply_to: dict | None = None) -> dict:
        async with self.session.begin() as s:
            extra = {k: v for k, v in (("attachment", attachment), ("reply_to", reply_to)) if v}
            m = Message(conversation_id=c.id, user_id=c.user_id, role="user", text=text, extra=extra)
            s.add(m)
            (await s.get(Conversation, c.id)).updated_at = now()
        return message_view(m, [], None)

    async def add_reply(self, c: Conversation, reply: dict, question: str, question_type: str) -> Message:
        extra = {k: reply[k] for k in ("sources", "jobs", "profile", "suggestions") if reply.get(k)}
        async with self.session.begin() as s:
            m = Message(conversation_id=c.id, user_id=c.user_id, role="assistant", text=reply["text"], extra=extra, question=question,
                        question_type=question_type, outcome=reply["outcome"], gap_topic=(reply.get("gap_topic") or "")[:120])
            s.add(m)
            (await s.get(Conversation, c.id)).updated_at = now()
        return m

    async def add_usage(self, conversation_id: str, message_id: str | None, calls: list[Usage]) -> list[LLMCall]:
        rows = [LLMCall(conversation_id=conversation_id, message_id=message_id, stage=u.stage, model=u.model, input_tokens=u.input_tokens,
                        cached_tokens=u.cached_tokens, output_tokens=u.output_tokens, thinking_tokens=u.thinking_tokens,
                        latency_ms=u.latency_ms, cost_usd=u.cost) for u in calls]
        async with self.session.begin() as s:
            s.add_all(rows)
        return rows

    async def unsummarised(self, conversation_id: str) -> tuple[str, int, list[dict]]:
        """Messages that have dropped out of the recent window but are not in the summary yet."""
        async with self.session() as s:
            c = await s.get(Conversation, conversation_id)
            messages = list(await s.scalars(select(Message).where(Message.conversation_id == conversation_id).order_by(Message.created_at)))
        end = max(len(messages) - RECENT_MESSAGES, 0)
        return c.summary, end, [{"role": m.role, "text": self._with_jobs(m)[:600]} for m in messages[c.summarised_count:end]]

    async def save_summary(self, conversation_id: str, summary: str, count: int) -> None:
        async with self.session.begin() as s:
            c = await s.get(Conversation, conversation_id)
            c.summary, c.summarised_count = summary, count

    async def get_profile(self, user_id: str) -> dict | None:
        async with self.session() as s:
            p = await s.get(Profile, user_id)
            return {**p.data, "updated_at": iso(p.updated_at)} if p else None

    async def save_profile(self, user_id: str, data: dict) -> None:
        async with self.session.begin() as s:
            await s.merge(Profile(user_id=user_id, data=data, updated_at=now()))

    async def delete_profile(self, user_id: str) -> None:
        """Forget the profile, including the copies shown inside old replies."""
        async with self.session.begin() as s:
            await s.execute(delete(Profile).where(Profile.user_id == user_id))
            for m in await s.scalars(select(Message).where(Message.user_id == user_id, Message.outcome.in_(["jobs_shown", "no_jobs", "jobs_unavailable"]))):
                m.extra = {k: v for k, v in (m.extra or {}).items() if k != "profile"}

    async def delete_conversation(self, conversation_id: str) -> None:
        async with self.session.begin() as s:
            for table in (Rating, Sentiment, LLMCall, Message):
                await s.execute(delete(table).where(table.conversation_id == conversation_id))
            await s.execute(delete(Conversation).where(Conversation.id == conversation_id))

    async def rate(self, message_id: str, user_id: str, rating: str | None) -> bool:
        async with self.session.begin() as s:
            m = await s.get(Message, message_id)
            if not m or m.user_id != user_id or m.role != "assistant":
                return False
            if rating is None:
                await s.execute(delete(Rating).where(Rating.message_id == message_id))
            else:
                await s.merge(Rating(message_id=m.id, conversation_id=m.conversation_id, rating=rating, created_at=now()))
            return True

    async def messages_since(self, user_id: str, seconds: int) -> int:
        async with self.session() as s:
            return await s.scalar(select(func.count()).select_from(Message).where(
                Message.user_id == user_id, Message.role == "user", Message.created_at > now() - timedelta(seconds=seconds))) or 0

    async def spent_today(self) -> float:
        async with self.session() as s:
            return await s.scalar(select(func.sum(LLMCall.cost_usd)).where(LLMCall.created_at > now() - timedelta(hours=24))) or 0.0
