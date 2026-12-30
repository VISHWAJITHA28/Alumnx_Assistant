"""Work that happens around a chat: the running summary and AI Evaluated sentiment."""
import asyncio
from datetime import timedelta

from sqlalchemy import exists, or_, select

from . import prompts
from .agent import data_block
from .config import Settings
from .db import Conversation, Message, Rating, Sentiment, now
from .llm import LLM, UsageLog
from .schemas import SentimentResult, Summary
from .store import Store

SUMMARISE_EVERY = 6


async def update_summary(store: Store, llm: LLM, settings: Settings, conversation_id: str) -> None:
    summary, count, older = await store.unsummarised(conversation_id)
    if len(older) < SUMMARISE_EVERY:
        return
    log = UsageLog()
    try:
        result = await llm.generate(log, "Summarise chat", settings.model, prompts.SUMMARISE,
                                    f"{data_block('summary so far', summary or 'none')}\n{data_block('newer messages', older)}", Summary)
        await store.save_summary(conversation_id, result.summary, count)
    finally:
        await store.add_usage(conversation_id, None, log.calls)


async def evaluate_quiet_chats(store: Store, llm: LLM, settings: Settings, limit: int = 8) -> int:
    """Judge sentiment for idle chats without a human rating, or whose last judgement is out of date."""
    async with store.session() as s:
        ids = list(await s.scalars(
            select(Conversation.id).outerjoin(Sentiment, Sentiment.conversation_id == Conversation.id).where(
                Conversation.updated_at < now() - timedelta(minutes=settings.quiet_minutes),
                ~exists().where(Rating.conversation_id == Conversation.id),
                exists().where(Message.conversation_id == Conversation.id, Message.role == "assistant"),
                or_(Sentiment.conversation_id.is_(None), Sentiment.created_at < Conversation.updated_at),
            ).order_by(Conversation.updated_at.desc()).limit(limit)))

    async def judge(conversation_id: str) -> bool:
        log = UsageLog()
        try:
            chat = [{"role": m["role"], "text": m["text"][:500]} for m in (await store.messages(conversation_id))[-16:]]
            result = await llm.generate(log, "Judge sentiment", settings.model, prompts.SENTIMENT, data_block("chat", chat), SentimentResult)
            async with store.session.begin() as s:
                await s.merge(Sentiment(conversation_id=conversation_id, rating=result.sentiment, reason=result.reason, created_at=now()))
            return True
        except Exception as error:
            print(f"sentiment failed: {type(error).__name__}")
            return False
        finally:
            await store.add_usage(conversation_id, None, log.calls)

    return sum(await asyncio.gather(*(judge(i) for i in ids)))
