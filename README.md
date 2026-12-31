# Alumnx AI Labs assistant

A WhatsApp-style web chat for Alumnx AI Labs. It answers from the Alumnx Knowledge Base, matches resumes to live jobs on the Alumnx portal, and shows the team what people ask, how they felt and what it cost.

- **Chat:** `/`. No sign-up. Chats are kept and can be reopened.
- **Dashboard:** `/dashboard`. Open to anyone with the link, with no sign-in.

## How it works

```mermaid
flowchart TD
  U[Chat: Next.js] --> G[API: FastAPI<br/>limits and file checks]
  G --> M[Load memory<br/>recent messages, summary, profile]
  M -->|message| R{Choose a route<br/>Gemini}
  M -->|resume| P[Read PDF or Word]
  R -->|Alumnx question| X[Find the top 5 sections<br/>meaning + exact words] --> A[Answer from those sections<br/>exact quotes]
  A --> F{Facts match?<br/>plain code}
  F -->|no, once| A
  F -->|yes| S[Send reply, save tokens and cost]
  F -->|fails twice| N[Say so, share contact, log the gap]
  A -->|not fully covered, once| W[Look wider<br/>12 sections] --> A
  A -->|still not covered| N
  P --> C[Remove contact details<br/>plain code] --> B[Build skills profile] --> L
  R -->|job search| L[Plan 3 to 5 searches]
  L --> J[Alumnx Jobs MCP<br/>2 search tools only] --> K[Merge, filter, score<br/>fixed formula] --> E[Explain the top 5]
  R -->|profile or small talk| T[Short reply]
  E --> S
  N --> S
  T --> S
  S --> D[(Supabase Postgres)] --> V[Dashboard]
  D <--> Q[AI Evaluated sentiment<br/>quiet, unrated chats]
```

## Why it is built this way

| Decision | Reason |
| --- | --- |
| Only the relevant Knowledge Base sections are sent | The full text is 7,912 tokens; the top 5 sections are about 970. Search by meaning and by exact words are combined, and the right section was in the top 5 for 29 of 29 test questions. |
| Chunks follow the document's headings | 43 chunks. Tables stay whole, so a fee is never separated from its program. |
| No vector database | 43 vectors fit in a file of about 300 KB and are compared in memory. pgvector is the next step if the Knowledge Base grows to thousands of chunks. |
| Answers must carry exact quotes, checked by code | Every number, date, link and email in an answer must appear in a quote from the cited section. A fee that belongs to another program fails the check. |
| Nothing is shown until it passes | The chat shows progress, then the finished answer. Users never see a wrong fee appear and change. |
| Jobs are ranked by a formula, not the model | Skills 45%, experience 25%, role 20%, location 10%. The same resume gives the same order, and each score can be opened in the chat. |
| One low-cost model | Gemini 3.1 Flash-Lite does every step, and code checks its facts. Gemini 3.5 Flash-Lite is used only when it is unavailable. |
| Prices carry start dates | Costs follow the rate on the day, so past costs stay right when a price changes. |
| No sign-up | Each browser gets its own signed token, so people can start at once and see only their own chats. The dashboard is open too. |
| Vercel and Supabase free tiers | No bills, and no cold start of about a minute as on Render's free tier. The backend keeps no state, so it can run anywhere. |

## Run it on your computer

You need Python 3.11 or later and Node 20.9 or later.

```bash
cd backend
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt   # macOS and Linux: .venv/bin/python
cp .env.example .env                                          # then fill it in
.venv/Scripts/python -m uvicorn app.main:app --port 8000
```

```bash
cd frontend
npm install
cp .env.example .env.local
npm run dev
```

Open http://localhost:3000. To try the interface without any keys, set `STUB_MODE=true` in `backend/.env`; you still need `SESSION_SECRET`.

## Check it

```bash
bash backend/scripts/test.sh                              # tests, no keys needed
cd backend
.venv/Scripts/python -m scripts.check_jobs "AI Engineer"  # what the jobs portal returns
.venv/Scripts/python -m evals.retrieval                   # does search find the right section
.venv/Scripts/python -m evals.run                         # 43 questions to the real agent, about 6 minutes
```

On 30 December 2026 the agent passed 42 of 43 questions on Gemini 3.1 Flash-Lite. In the one miss the user was correctly told there is no confirmed answer, but the reply was recorded as a failed check instead of a gap in the Knowledge Base. Two earlier runs that day, with 40 questions, scored 38: they led to fixes in the search, the fact check and the routing, and to a correction of one test that was too strict. An answered question used about 1,950 input and 550 output tokens and cost $0.0013 on average.

After changing `backend/kb/knowledge_base.md`, run `python -m scripts.build_vectors` from `backend`.

## Deploy for free

1. **Supabase:** create a project. Under **Connect**, copy the **Transaction pooler** address (port 6543). Tables are created on first start. `backend/vercel.json` runs the backend in Dublin (`dub1`), next to a database in `eu-west-1`; if yours is elsewhere, change it to the nearest Vercel region, because each reply makes several queries.
2. **Backend on Vercel:** import this repository and set the root directory to `backend`. Add `GEMINI_API_KEY`, `GEMINI_BASE_URL`, `JOBS_MCP_URL`, `SESSION_SECRET`, `DATABASE_URL`, `CRON_SECRET` and `ALLOWED_ORIGINS`.
3. **Frontend on Vercel:** import the same repository again with the root directory `frontend`. Set `NEXT_PUBLIC_API_URL` to the backend's address.
4. Set the backend's `ALLOWED_ORIGINS` to the frontend's address and redeploy the backend.
5. Open `<backend>/api/health`. It names any setting that is missing.

## Privacy and security

- Keys and the MCP link exist only as backend environment variables.
- `post_job` is not on the allowed tool list, and a test proves it is never called.
- When matches use a resume from an earlier chat, the assistant says so and gives its date. The dashboard hides resume file names.
- Resumes are read in memory. Name, email, phone, links and address are removed before any model or the portal sees the text. The file and its text are not stored; the skills profile is, until the user deletes it. Name removal relies on the name being near the top.
- The dashboard is open for this demo, so anyone with its link can read the chats. It hides emails, phone numbers and links that people typed, and the chat page says so before the first message. For real use, put it behind a sign-in.
- In the chat, each browser holds a signed token that opens only its own chats. Anyone with a user's private link can read those chats.
- Row-level security is on with no public policies, so Supabase's own API exposes nothing.
- Per-user message limits and a daily spending cap protect the Gemini credits.

## Known limits

- **The Talent Hunt key is small:** 30 requests a minute and $0.55 a month. A question uses three to five requests, so about eight questions a minute can be answered across all users. Beyond that the app waits up to 30 seconds, then asks the user to try again. `DAILY_BUDGET_USD` (default 0.25) sets the daily spending cap.
- Requests through that key are visible to the Talent Hunt organisers.
- The fact check covers figures, dates, links and quotes. A wrong statement with no figure in it could still pass, which is what the test questions are for.
- The Knowledge Base and the participant guide disagree on the Talent Hunt start (28 or 29 December) and on when interns are announced (by 6, or on 7, January). The assistant follows the Knowledge Base.
- AI Evaluated sentiment runs when the dashboard opens and once a day, not continuously.

## Where things are

```
backend/app/agent.py      the LangGraph agent, start here
backend/app/facts.py      the fact check        backend/app/retrieval.py  finding sections
backend/app/jobs.py       the MCP client        backend/app/ranking.py    the job score
backend/app/resume.py     reading and redaction backend/app/pricing.py    token prices
backend/app/analytics.py  dashboard numbers     backend/kb/               the Knowledge Base
frontend/src/components/  chat and dashboard
```







