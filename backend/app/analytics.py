"""Numbers for the dashboard. Human Provided and AI Evaluated feedback are never added together unlabelled."""
from collections import Counter, defaultdict
from datetime import timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select

from .db import Conversation, LLMCall, Message, Rating, Sentiment, now
from .resume import hide_contacts
from .store import Store, iso, usage_totals

IST = ZoneInfo("Asia/Kolkata")
MAX_CHATS = 200  # listed on the dashboard
RATINGS = ("happy", "neutral", "not_happy")


def ist_day(value) -> str:
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).astimezone(IST).date().isoformat()


async def dashboard(store: Store, days: int) -> dict:
    since = now() - timedelta(days=days)
    async with store.session() as s:
        messages = list(await s.scalars(select(Message).where(Message.created_at > since).order_by(Message.created_at)))
        calls = list(await s.scalars(select(LLMCall).where(LLMCall.created_at > since)))
        ids = {m.conversation_id for m in messages}
        conversations = {c.id: c for c in await s.scalars(select(Conversation).where(Conversation.updated_at > since)) if c.id in ids}
        ratings = [r for r in await s.scalars(select(Rating).order_by(Rating.created_at)) if r.conversation_id in ids]
        sentiments = {x.conversation_id: x for x in await s.scalars(select(Sentiment)) if x.conversation_id in ids}

    replies = [m for m in messages if m.role == "assistant"]
    human: dict[str, Counter] = defaultdict(Counter)  # every reply can be rated, so one chat can hold several ratings
    for r in ratings:
        human[r.conversation_id][r.rating] += 1

    def feeling(conversation_id: str) -> tuple[Counter, str | None, str]:
        if conversation_id in human:
            return human[conversation_id], "Human Provided", ""
        if x := sentiments.get(conversation_id):
            return Counter([x.rating]), "AI Evaluated", hide_contacts(x.reason)
        return Counter(), None, ""

    by_source = {"Human Provided": Counter(), "AI Evaluated": Counter()}
    for conversation_id in ids:
        counts, source, _ = feeling(conversation_id)
        if source:
            by_source[source] += counts

    daily: dict[str, dict] = defaultdict(lambda: {"tokens": 0, "cost": 0.0, "questions": 0, "asked": 0, "answered": 0})
    today = now().astimezone(IST).date()
    first = min((ist_day(m.created_at) for m in messages), default=today.isoformat())
    for back in range(days, -1, -1):
        day = (today - timedelta(days=back)).isoformat()
        if day >= first:
            daily[day]  # quiet days still show as zero
    for c in calls:
        d = daily[ist_day(c.created_at)]
        d["tokens"] += c.input_tokens + c.output_tokens + c.thinking_tokens
        d["cost"] += c.cost_usd
    for m in replies:
        daily[ist_day(m.created_at)]["questions"] += 1
    alumnx = [m for m in replies if m.outcome in ("answered", "not_in_kb", "check_failed") and m.question_type != "Jobs and resume"]
    for m in alumnx:
        daily[ist_day(m.created_at)]["asked"] += 1
        daily[ist_day(m.created_at)]["answered"] += m.outcome == "answered"

    gaps: dict[str, dict] = {}
    for m in replies:
        if m.gap_topic:
            g = gaps.setdefault(m.gap_topic.lower().strip(), {"topic": m.gap_topic, "count": 0, "example": hide_contacts(m.question), "last": ""})
            g["count"] += 1
            g["last"] = iso(m.created_at)

    calls_by_chat = defaultdict(list)
    for c in calls:
        calls_by_chat[c.conversation_id].append(c)
    replies_by_chat = defaultdict(list)
    for m in replies:
        replies_by_chat[m.conversation_id].append(m)
    rows = []
    for c in sorted(conversations.values(), key=lambda c: c.updated_at, reverse=True)[:MAX_CHATS]:
        counts, source, reason = feeling(c.id)
        usage = usage_totals(calls_by_chat[c.id])
        own = replies_by_chat[c.id]
        rows.append({"id": c.id, "title": hide_contacts(c.title), "updated_at": iso(c.updated_at), "ratings": {r: counts[r] for r in RATINGS}, "source": source, "reason": reason,
                     "questions": len(own),
                     # what the dashboard filters by when a day, topic or gap is selected
                     "days": sorted({ist_day(m.created_at) for m in own}), "types": sorted({m.question_type or "Other" for m in own}),
                     "gaps": sorted({m.gap_topic for m in own if m.gap_topic}, key=str.lower),
                     "input": usage["input"], "output": usage["output"], "cost": usage["cost"]})

    totals = usage_totals(calls)
    return {
        "totals": {"conversations": len(ids), "questions": len(replies), "tokens": totals["input"] + totals["output"], "input": totals["input"],
                   "output": totals["output"], "cached": totals["cached"], "cost": totals["cost"],
                   "answered": sum(m.outcome == "answered" for m in alumnx), "asked": len(alumnx)},
        "question_types": [{"name": n, "count": c} for n, c in Counter(m.question_type or "Other" for m in replies).most_common()],
        "feedback": {"by_source": {name: {r: counts[r] for r in RATINGS} for name, counts in by_source.items()},
                     "rated_chats": len(human),
                     "not_judged": sum(1 for i in ids if feeling(i)[1] is None)},
        "daily": [{"day": d, **v} for d, v in sorted(daily.items())],
        "stages": sorted(totals["stages"], key=lambda s: -s["cost"]),
        "gaps": sorted(gaps.values(), key=lambda g: (-g["count"], g["topic"])),
        "conversations": rows,
    }


def without_private_details(messages: list[dict]) -> list[dict]:
    """Hides contact details people typed, and resume file names, which usually contain the person's name."""
    names = {m["attachment"]["name"]: "Resume." + m["attachment"]["name"].rsplit(".", 1)[-1].lower() for m in messages if m.get("attachment")}
    for m in messages:
        for part, key in (("attachment", "name"), ("reply_to", "text")):
            if m.get(part) and m[part][key] in names:
                m[part] = {**m[part], key: names[m[part][key]]}
        if m["role"] == "user":
            m["text"] = hide_contacts(m["text"])
        if (m.get("reply_to") or {}).get("role") == "user":
            m["reply_to"] = {**m["reply_to"], "text": hide_contacts(m["reply_to"]["text"])}
    return messages


async def conversation_detail(store: Store, conversation_id: str) -> dict | None:
    async with store.session() as s:
        c = await s.get(Conversation, conversation_id)
        x = await s.get(Sentiment, conversation_id)
    if not c:
        return None
    messages, usage = await store.messages_and_usage(conversation_id)
    return {"id": c.id, "title": hide_contacts(c.title), "messages": without_private_details(messages), "usage": usage,
            "ai_sentiment": {"rating": x.rating, "reason": hide_contacts(x.reason)} if x else None}
