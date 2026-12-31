import io
import json
from datetime import date

import pytest
from docx import Document
from fastapi.testclient import TestClient

from app.config import get_settings
from app.pricing import cost_usd


@pytest.fixture
def client(tmp_path, monkeypatch):
    for name, value in {"STUB_MODE": "true", "SESSION_SECRET": "s", "QUIET_MINUTES": "0",
                        "DATABASE_URL": f"sqlite+aiosqlite:///{(tmp_path / 't.db').as_posix()}"}.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    monkeypatch.setattr("app.stubs.DELAY", 0)
    from app.main import app
    with TestClient(app) as c:
        yield c
    get_settings.cache_clear()


def login(client):
    return {"Authorization": f"Bearer {client.post('/api/guest').json()['token']}"}


def send(client, headers, message="", conversation_id="", file=None):
    r = client.post("/api/chat", headers=headers, data={"message": message, "conversation_id": conversation_id}, files={"file": file} if file else None)
    assert r.status_code == 200, r.text
    return [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]


def resume():
    d = Document()
    d.add_paragraph("Asha Verma")
    d.add_paragraph("asha@example.com")
    d.add_paragraph("Backend engineer in Hyderabad with 3 years building Python, FastAPI, Docker and AWS services. " * 4)
    b = io.BytesIO()
    d.save(b)
    return ("cv.docx", b.getvalue())


def test_whole_journey(client):
    me = login(client)
    events = send(client, me, "Standard fee for engineers moving into FDE roles, with GST?")
    chat = events[0]["conversation"]["id"]
    assert events[1]["type"] == "progress" and events[-1]["type"] == "reply"
    answer = events[-1]["message"]
    assert "20,060" in answer["text"] and answer["sources"]
    assert len(answer["suggestions"]["related"]) == len(answer["suggestions"]["programs"]) == 2
    assert [s["stage"] for s in answer["usage"]["stages"]] == ["Route", "Answer"]

    events = send(client, me, conversation_id=chat, file=resume())
    jobs = events[-1]["message"]
    assert jobs["jobs"][0]["url"].startswith("https://") and jobs["profile"]["years_experience"] == 3
    assert events[-1]["usage"]["input"] > jobs["usage"]["input"]

    client.put(f"/api/messages/{jobs['id']}/rating", headers=me, json={"rating": "happy"})
    reopened = client.get(f"/api/conversations/{chat}", headers=me).json()
    assert len(reopened["messages"]) == 4 and reopened["messages"][-1]["rating"] == "happy"
    assert "asha@example.com" not in json.dumps(reopened)

    fees = reopened["messages"][1]["id"]
    client.put(f"/api/messages/{fees}/rating", headers=me, json={"rating": "neutral"})

    # A second chat, left unrated, is judged by the AI and stays separate
    send(client, me, "Do you offer hostel accommodation nearby?")
    assert client.post("/api/admin/evaluate").json() == {"evaluated": 1}
    data = client.get("/api/admin/dashboard").json()
    assert data["feedback"]["by_source"]["Human Provided"] == {"happy": 1, "neutral": 1, "not_happy": 0}  # both reactions in one chat count
    assert data["feedback"]["rated_chats"] == 1
    assert next(c for c in data["conversations"] if c["id"] == chat)["ratings"] == {"happy": 1, "neutral": 1, "not_happy": 0}
    assert sum(data["feedback"]["by_source"]["AI Evaluated"].values()) == 1
    assert data["gaps"] and data["totals"]["conversations"] == 2
    detail = client.get(f"/api/admin/conversations/{chat}").json()
    assert detail["usage"]["stages"] and "cv.docx" not in json.dumps(detail) and "Resume.docx" in json.dumps(detail)
    assert "cv.docx" in json.dumps(reopened)  # the person who sent it still sees the real name

    assert client.get("/api/profile", headers=me).json()["skills"]
    client.delete("/api/profile", headers=me)
    assert client.get("/api/profile", headers=me).json() is None
    assert client.delete(f"/api/conversations/{chat}", headers=me).status_code == 204
    assert client.get(f"/api/conversations/{chat}", headers=me).status_code == 404


def test_users_cannot_reach_each_other_or_the_dashboard(client):
    me, other = login(client), login(client)
    events = send(client, me, "What programs do you offer?")
    chat, reply = events[0]["conversation"]["id"], events[-1]["message"]["id"]
    assert client.get(f"/api/conversations/{chat}", headers=other).status_code == 404
    assert client.put(f"/api/messages/{reply}/rating", headers=other, json={"rating": "happy"}).status_code == 404
    assert client.post("/api/chat", headers=other, data={"message": "hi", "conversation_id": chat}).status_code == 404
    assert client.get("/api/conversations", headers={"Authorization": "Bearer x.y"}).status_code == 401
    assert client.get("/api/cron/evaluate").status_code == 401


def test_limits(client):
    me = login(client)
    assert client.post("/api/chat", headers=me, data={"message": "x" * 2001}).status_code == 400
    assert client.post("/api/chat", headers=me, files={"file": ("a.pdf", b"0" * (4 * 1024 * 1024 + 1))}).status_code == 413
    for _ in range(get_settings().messages_per_minute):
        send(client, me, "hello")
    assert client.post("/api/chat", headers=me, data={"message": "hello"}).status_code == 429


def test_price_changes_on_1_january():
    call = ("gemini-3.8-flash", 1_000_000, 0, 1_000_000)
    assert cost_usd(call[0], date(2026, 12, 31), *call[1:]) == 4.5
    assert cost_usd(call[0], date(2027, 1, 1), *call[1:]) == 9.0


def test_replying_to_a_selected_message_is_saved_and_reaches_the_assistant(client, monkeypatch):
    me, prompts = login(client), []
    events = send(client, me, "What programs do you offer?")
    chat, answer = events[0]["conversation"]["id"], events[-1]["message"]
    from app.main import app
    generate = app.state.llm.generate

    async def spy(log, stage, model, system, prompt, schema):
        prompts.append(prompt)
        return await generate(log, stage, model, system, prompt, schema)

    monkeypatch.setattr(app.state.llm, "generate", spy)
    part = answer["text"].replace("**", "")[:30]

    def reply_to(message_id, quote, **extra):
        return client.post("/api/chat", headers=me, data={"message": "Tell me more about this", "conversation_id": chat, "reply_to": message_id, "quote": quote} | extra)

    assert reply_to(answer["id"], part).status_code == 200
    assert "selected assistant message" in prompts[0] and part.strip() in prompts[0]
    assert reply_to(answer["id"], "words that were never said").status_code == 200
    saved = [m["reply_to"] for m in client.get(f"/api/conversations/{chat}", headers=me).json()["messages"] if "reply_to" in m]
    assert saved[0] == {"id": answer["id"], "role": "assistant", "text": part.strip()}
    assert "never said" not in saved[1]["text"]
    assert reply_to("missing", "").status_code == 404
    assert reply_to(answer["id"], "", conversation_id="").status_code == 404


def test_dashboard_rows_carry_what_the_filters_need(client):
    me = login(client)
    send(client, me, "Do you offer hostel accommodation nearby?")
    data = client.get("/api/admin/dashboard").json()
    row, today = data["conversations"][0], data["daily"][-1]
    assert row["days"] == [today["day"]] and row["types"] == [data["question_types"][0]["name"]]
    assert row["gaps"] == [data["gaps"][0]["topic"]]
    assert (today["asked"], today["answered"]) == (data["totals"]["asked"], data["totals"]["answered"])


def test_the_open_dashboard_hides_contact_details_people_typed(client):
    me = login(client)
    send(client, me, "What is the fee? Mail me at asha@example.com or call 98765 43210")
    [row] = client.get("/api/admin/dashboard").json()["conversations"]
    shown = json.dumps([row, client.get("/api/admin/dashboard").json(), client.get(f"/api/admin/conversations/{row['id']}").json()])
    assert "asha@example.com" not in shown and "43210" not in shown and "[email]" in shown
    own = json.dumps(client.get(f"/api/conversations/{row['id']}", headers=me).json())
    assert "asha@example.com" in own  # the person still sees what they wrote
