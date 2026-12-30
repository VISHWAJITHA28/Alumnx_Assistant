"""HTTP API. The chat endpoint streams progress, then the checked reply."""
import asyncio
import json
import os
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from . import analytics
from .agent import Agent, Upload
from .auth import check_password, current_admin, current_user, make_token, new_guest
from .background import evaluate_quiet_chats, update_summary
from .config import get_settings
from .db import create_tables, make_engine
from .jobs import McpJobs
from .retrieval import Retriever
from .llm import BudgetUsedUp, GeminiLLM, LLMBusy, UsageLog
from .suggestions import suggest
from .store import Store, message_view

MAX_MESSAGE_CHARS = 2000


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    if os.getenv("VERCEL") and settings.database_url.startswith("sqlite"):
        raise RuntimeError("DATABASE_URL is not set. Vercel has no lasting disk, so a Supabase Postgres URL is required.")
    engine = make_engine(settings.database_url)
    await create_tables(engine)
    if settings.stub_mode:
        from .stubs import StubJobs, StubLLM
        llm, jobs, retriever = StubLLM(), StubJobs(), Retriever(None)
    else:
        llm = GeminiLLM(settings.gemini_api_key, settings.fallback_model, settings.gemini_base_url) if settings.gemini_api_key else None
        retriever = Retriever(llm.client if llm else None)
        jobs = McpJobs(settings.jobs_mcp_url) if settings.jobs_mcp_url else None
    app.state.store, app.state.llm = Store(engine), llm
    app.state.agent = Agent(llm, jobs, retriever, settings) if llm else None
    yield
    await engine.dispose()


app = FastAPI(title="Alumnx AI Labs assistant", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(CORSMiddleware, allow_origins=get_settings().origins, allow_methods=["GET", "POST", "PUT", "DELETE"],
                   allow_headers=["Authorization", "Content-Type"])


def store() -> Store:
    return app.state.store


@app.get("/api/health")
async def health():
    settings = get_settings()
    return {"ok": not settings.missing(), "missing_settings": settings.missing(), "stub_mode": settings.stub_mode}


@app.post("/api/guest")
async def guest():
    return {"token": new_guest()}


# Chat

async def own_chat(conversation_id: str, user: str = Depends(current_user)):
    conversation = await store().owned(conversation_id, user)
    if not conversation:
        raise HTTPException(404, "That chat was not found.")
    return conversation


@app.get("/api/conversations")
async def conversations(user: str = Depends(current_user)):
    return await store().list_conversations(user)


@app.get("/api/conversations/{conversation_id}")
async def conversation(chat=Depends(own_chat)):
    messages, usage = await store().messages_and_usage(chat.id)
    return {"id": chat.id, "title": chat.title, "messages": messages, "usage": usage}


@app.delete("/api/conversations/{conversation_id}", status_code=204)
async def delete_conversation(chat=Depends(own_chat)):
    await store().delete_conversation(chat.id)


async def enforce_limits(user: str) -> None:
    settings = get_settings()
    if await store().messages_since(user, 60) >= settings.messages_per_minute:
        raise HTTPException(429, "You're sending messages quickly. Wait a minute, then try again.")
    if await store().messages_since(user, 86_400) >= settings.messages_per_day:
        raise HTTPException(429, "You've reached today's message limit. Please come back tomorrow.")
    if await store().spent_today() >= settings.daily_budget_usd:
        raise HTTPException(429, "The assistant has reached its daily limit. Please try again tomorrow.")


@app.post("/api/chat")
async def chat(user: str = Depends(current_user), message: str = Form(""), conversation_id: str = Form(""),
               reply_to: str = Form(""), quote: str = Form(""), file: UploadFile | None = File(None)):
    settings = get_settings()
    if app.state.agent is None:
        raise HTTPException(503, "The assistant is not set up yet: GEMINI_API_KEY is missing on the server.")
    text = message.strip()
    if not text and not file:
        raise HTTPException(400, "Type a message or attach a resume.")
    if len(text) > MAX_MESSAGE_CHARS:
        raise HTTPException(400, f"Please keep messages under {MAX_MESSAGE_CHARS} characters.")
    upload = attachment = None
    if file:
        data = await file.read(settings.max_upload_bytes + 1)
        await file.close()
        if len(data) > settings.max_upload_bytes:
            raise HTTPException(413, "That file is over 4 MB. Please send a smaller one.")
        upload = Upload(file.filename or "resume", data)
        attachment = {"name": upload.filename[:120], "size": len(data)}
    await enforce_limits(user)

    if conversation_id:
        conversation = await store().owned(conversation_id, user)
        if not conversation:
            raise HTTPException(404, "That chat was not found.")
    quoted = None
    if reply_to:
        quoted = await store().quoted(conversation_id, reply_to, quote[:MAX_MESSAGE_CHARS])
        if not quoted:
            raise HTTPException(404, "The message you're replying to was not found.")
    if not conversation_id:
        conversation = await store().create_conversation(user, (text or "Resume and job matches")[:60])

    memory = await store().load_memory(conversation)
    sent = await store().add_user_message(conversation, text, attachment, quoted)
    memory["reply_to"] = quoted
    queue: asyncio.Queue = asyncio.Queue()
    # A separate task, so the reply is still saved if the browser disconnects.
    task = asyncio.create_task(run_agent(queue, conversation, memory, text, upload))
    app.state.tasks = {t for t in getattr(app.state, "tasks", set()) if not t.done()} | {task}

    async def events():
        yield sse({"type": "started", "conversation": {"id": conversation.id, "title": conversation.title}, "message": sent})
        while (event := await queue.get()) is not None:
            yield sse(event)

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


def sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


async def run_agent(queue: asyncio.Queue, conversation, memory: dict, text: str, upload: Upload | None) -> None:
    log, saved, final = UsageLog(), None, {}
    db = store()
    try:
        state = {**memory, "text": text, "upload": upload, "log": log}
        async for mode, chunk in app.state.agent.graph.astream(state, stream_mode=["custom", "values"]):
            if mode == "custom":
                await queue.put(chunk)
            else:
                final = chunk
        if final.get("new_profile"):
            await db.save_profile(conversation.user_id, final["new_profile"])
        saved = await db.add_reply(conversation, final["reply"] | {"suggestions": suggest(final)}, final.get("question", text), final.get("question_type", ""))
    except Exception as error:
        print(f"chat failed: {type(error).__name__}: {str(error)[:200]}")
        if isinstance(error, BudgetUsedUp):
            message = "The assistant has reached its monthly limit, so it can't answer right now. You can reach the Alumnx team at support@alumnx.com."
        elif isinstance(error, LLMBusy):
            message = "The assistant is busy right now. Please try again in a minute."
        else:
            message = "Something went wrong while preparing the reply. Please try again."
        await queue.put({"type": "error", "message": message})
    try:
        calls = await db.add_usage(conversation.id, saved.id if saved else None, log.calls)
        if saved:
            await queue.put({"type": "reply", "message": message_view(saved, calls, None), "usage": await db.conversation_usage(conversation.id)})
            await update_summary(db, app.state.llm, get_settings(), conversation.id)
    except Exception as error:
        print(f"after-reply work failed: {type(error).__name__}")
    finally:
        await queue.put(None)


class RatingBody(BaseModel):
    rating: Literal["happy", "neutral", "not_happy"] | None


@app.put("/api/messages/{message_id}/rating", status_code=204)
async def rate(message_id: str, body: RatingBody, user: str = Depends(current_user)):
    if not await store().rate(message_id, user, body.rating):
        raise HTTPException(404, "That reply was not found.")


@app.get("/api/profile")
async def profile(user: str = Depends(current_user)):
    return await store().get_profile(user)


@app.delete("/api/profile", status_code=204)
async def delete_profile(user: str = Depends(current_user)):
    await store().delete_profile(user)


# Dashboard

class LoginBody(BaseModel):
    password: str


@app.post("/api/admin/login")
async def admin_login(body: LoginBody):
    if not check_password(body.password):
        await asyncio.sleep(1)  # slows down guessing
        raise HTTPException(401, "That password is not right.")
    return {"token": make_token("admin", "dashboard", seconds=12 * 3600)}


@app.get("/api/admin/dashboard", dependencies=[Depends(current_admin)])
async def dashboard(days: int = 30):
    return await analytics.dashboard(store(), min(max(days, 1), 365))


@app.get("/api/admin/conversations/{conversation_id}", dependencies=[Depends(current_admin)])
async def conversation_detail(conversation_id: str):
    if not (detail := await analytics.conversation_detail(store(), conversation_id)):
        raise HTTPException(404, "That chat was not found.")
    return detail


async def evaluate() -> dict:
    if app.state.llm is None or await store().spent_today() >= get_settings().daily_budget_usd:
        return {"evaluated": 0}
    return {"evaluated": await evaluate_quiet_chats(store(), app.state.llm, get_settings())}


@app.post("/api/admin/evaluate", dependencies=[Depends(current_admin)])
async def evaluate_now():
    """The dashboard calls this when it opens, so sentiment is current without a paid scheduler."""
    return await evaluate()


@app.get("/api/cron/evaluate")
async def evaluate_on_schedule(authorization: str = Header("")):
    """Daily Vercel Cron, which sends CRON_SECRET as a bearer token."""
    secret = get_settings().cron_secret
    if not secret or authorization != f"Bearer {secret}":
        raise HTTPException(401, "Not allowed.")
    return await evaluate()
