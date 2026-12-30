"""The LangGraph agent: one graph, explicit routes, and code that checks answers before they are sent.

route -> find_sections -> answer -> check_facts (one retry) -> reply | not_in_kb
      -> read_resume -> build_profile -> plan_search -> search_jobs -> rank_jobs -> explain_jobs
      -> profile_chat | saved_data | small_talk | ask_for_resume | clarify
"""
import asyncio
import json
import re
from datetime import datetime
from dataclasses import dataclass
from typing import Any, TypedDict
from zoneinfo import ZoneInfo

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from . import prompts
from .config import Settings
from .facts import check_answer
from .jobs import Job, JobSource, JobsUnavailable
from .kb import Section, sections_text
from .llm import LLM, UsageLog
from .ranking import Criteria, RankedJob, rank
from .retrieval import Retriever
from .resume import ResumeError, read_resume, remove_contact_details
from .schemas import (JobReasons, KBAnswer, QuestionType, RouteChoice, SearchPlan, ShortReply, SkillsProfile)

MAX_ATTEMPTS = 2
FIRST_LOOK, WIDER_LOOK = 5, 12  # sections sent to the model


@dataclass
class Upload:
    filename: str
    data: bytes


class State(TypedDict, total=False):
    # Loaded before the run
    text: str
    upload: Upload | None
    history: list[dict]
    reply_to: dict | None  # the earlier message the user selected and answered
    summary: str
    profile: dict
    profile_date: str  # when the saved profile was made, such as 29 Dec
    last_jobs: list[dict]
    log: UsageLog
    # Filled in along the way
    route: str
    question: str
    question_type: str
    sections: list[Section]
    looks: int
    partial: dict[str, Any]  # a checked answer to part of the question, kept while looking further
    attempts: int
    draft: KBAnswer
    problems: list[str]
    resume_text: str
    new_profile: dict
    plan: SearchPlan
    found_jobs: list[Job]
    ranked: list[RankedJob]
    reply: dict[str, Any]


def data_block(name: str, value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return f"<data name=\"{name}\">\n{text.replace('</data', '< /data')}\n</data>"


def chat_context(state: State) -> str:
    recent = "\n".join(f"{m['role']}: {m['text'][:700]}" for m in state.get("history", []))
    return (data_block("summary of earlier chat", state.get("summary") or "none") + "\n"
            + data_block("recent messages", recent or "none")
            + (f"\nThe latest message is a reply to this selected {quoted['role']} message:\n" + data_block("selected message", quoted["text"])
               if (quoted := state.get("reply_to")) else ""))


def reply(text: str, outcome: str, **extra: Any) -> dict:
    return {"reply": {"text": text.strip(), "outcome": outcome, **extra}}


def plain(text: str) -> str:
    """Job cards show text as it is, so bold markers are taken out."""
    return text.replace("**", "").strip()


def progress(label: str) -> None:
    get_stream_writer()({"type": "progress", "label": label})


class Agent:
    def __init__(self, llm: LLM, jobs: JobSource | None, retriever: Retriever, settings: Settings):
        self.llm, self.jobs, self.retriever, self.model = llm, jobs, retriever, settings.model
        self.graph = self._build()

    def _build(self):
        g = StateGraph(State)
        for node in (self.route, self.find_sections, self.answer, self.check_facts, self.send_answer, self.not_in_kb, self.read_resume,
                     self.build_profile, self.plan_search, self.search_jobs, self.rank_jobs, self.explain_jobs,
                     self.profile_chat, self.saved_data, self.small_talk, self.ask_for_resume, self.clarify):
            g.add_node(node.__name__, node)
        g.add_conditional_edges(START, lambda s: "read_resume" if s.get("upload") else "route", ["read_resume", "route"])
        g.add_conditional_edges("route", self._after_route,
                                ["find_sections", "plan_search", "ask_for_resume", "profile_chat", "saved_data", "small_talk", "clarify"])
        g.add_edge("find_sections", "answer")
        g.add_edge("answer", "check_facts")
        g.add_conditional_edges("check_facts", self._after_check, ["send_answer", "answer", "find_sections", "not_in_kb"])
        g.add_conditional_edges("read_resume", lambda s: END if s.get("reply") else "build_profile", [END, "build_profile"])
        g.add_edge("build_profile", "plan_search")
        g.add_edge("plan_search", "search_jobs")
        g.add_conditional_edges("search_jobs", lambda s: END if s.get("reply") else "rank_jobs", [END, "rank_jobs"])
        g.add_conditional_edges("rank_jobs", lambda s: END if s.get("reply") else "explain_jobs", [END, "explain_jobs"])
        for last in ("send_answer", "not_in_kb", "explain_jobs", "profile_chat", "saved_data", "small_talk", "ask_for_resume", "clarify"):
            g.add_edge(last, END)
        return g.compile()

    # Routing

    async def route(self, state: State) -> dict:
        progress("Reading your message")
        has_profile = "yes" if state.get("profile") else "no"
        choice = await self.llm.generate(
            state["log"], "Route", self.model, prompts.ROUTER,
            f"{chat_context(state)}\nSaved profile: {has_profile}\n{data_block('latest message', state['text'])}", RouteChoice)
        return {"route": choice.route, "question_type": choice.question_type.value,
                "question": choice.standalone_question or state["text"],
                "draft": KBAnswer(evidence=[], found=False, answer=choice.clarifying_question)}

    @staticmethod
    def _after_route(state: State) -> str:
        if state["route"] == "resume_help":
            return "plan_search" if state.get("profile") else "ask_for_resume"
        return {"alumnx": "find_sections", "job_search": "plan_search", "profile_chat": "profile_chat", "saved_data": "saved_data",
                "small_talk": "small_talk", "unclear": "clarify"}[state["route"]]

    # Alumnx questions

    async def find_sections(self, state: State) -> dict:
        """The first look takes the 5 closest sections. If they don't hold the answer, look once more, wider."""
        wider = "sections" in state
        progress("Looking further" if wider else "Looking through the Alumnx Knowledge Base")
        found = await self.retriever.find(state["log"], state["question"], WIDER_LOOK if wider else FIRST_LOOK)
        update = {"sections": found, "attempts": 0, "looks": state.get("looks", 0) + 1}
        if wider and state["draft"].found:
            update["partial"] = self.send_answer(state)
        return update

    async def answer(self, state: State) -> dict:
        attempts = state.get("attempts", 0)
        if attempts:
            progress("Rechecking the details")
        today = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%A, %d %B %Y")
        prompt = f"Today is {today} (do not quote this date).\n{chat_context(state)}\n{data_block('question', state['question'])}\n{data_block('original wording', state['text'])}\n\nKNOWLEDGE BASE SECTIONS\n{sections_text(state['sections'])}"
        if attempts:
            prompt += ("\nYour last draft failed an automatic check. Fix these problems:\n- " + "\n- ".join(state["problems"])
                       + "\n" + data_block("last draft", state["draft"].answer))
        draft = await self.llm.generate(state["log"], "Answer", self.model, prompts.ANSWER, prompt, KBAnswer)
        return {"draft": draft, "attempts": attempts + 1}

    def check_facts(self, state: State) -> dict:
        draft = state["draft"]
        if not draft.found:
            return {"problems": []}
        progress("Checking facts and figures")
        if not draft.answer.strip():
            return {"problems": ["The answer was empty."]}
        return {"problems": check_answer(draft.answer, [(e.section_id, e.quote) for e in draft.evidence], {s.id: s for s in state["sections"]}, state["text"])}

    @staticmethod
    def _after_check(state: State) -> str:
        if not state["draft"].found:
            return "find_sections" if state["looks"] < 2 else "not_in_kb"
        if not state["problems"]:
            return "find_sections" if state["draft"].missing_topic.strip() and state["looks"] < 2 else "send_answer"
        return "answer" if state["attempts"] < MAX_ATTEMPTS else "not_in_kb"

    def send_answer(self, state: State) -> dict:
        draft, sections = state["draft"], {s.id: s for s in state["sections"]}
        cited = dict.fromkeys(e.section_id.strip("[] ") for e in draft.evidence)
        sources = [{"id": s, "title": sections[s].title.split(" > ")[-1]} for s in cited]
        return reply(draft.answer, "answered", sources=sources, gap_topic=draft.missing_topic)

    def not_in_kb(self, state: State) -> dict:
        if state.get("partial"):
            return state["partial"]
        failed = state["draft"].found
        topic = state["draft"].missing_topic or state["question"][:80]
        return reply(prompts.NOT_IN_KB, "check_failed" if failed else "not_in_kb", gap_topic=topic)

    # Resume and jobs

    async def read_resume(self, state: State) -> dict:
        progress("Reading your resume")
        upload = state["upload"]
        base = {"upload": None, "question_type": QuestionType.JOBS.value, "question": state["text"] or "Resume upload"}
        try:
            text = await asyncio.to_thread(read_resume, upload.filename, upload.data)
        except ResumeError as error:
            return base | reply(str(error), "file_problem")
        return base | {"resume_text": remove_contact_details(text)}

    async def build_profile(self, state: State) -> dict:
        progress("Picking out your skills and experience")
        profile = await self.llm.generate(state["log"], "Build profile", self.model, prompts.PROFILE,
                                          data_block("resume", state["resume_text"]), SkillsProfile)
        return {"new_profile": profile.model_dump(), "profile": profile.model_dump()}

    async def plan_search(self, state: State) -> dict:
        progress("Planning the job search")
        plan = await self.llm.generate(
            state["log"], "Plan search", self.model, prompts.PLAN,
            f"{chat_context(state)}\n{data_block('saved profile', state.get('profile') or 'none')}\n"
            f"{data_block('latest message', state['text'] or 'Find jobs that match my resume')}", SearchPlan)
        return {"plan": plan}

    async def search_jobs(self, state: State) -> dict:
        progress("Searching Alumnx Jobs")
        if self.jobs is None:
            return reply("Job search isn't connected right now. You can browse openings at alumnx.com/jobs.", "jobs_unavailable")
        profile = state.get("profile") or {}
        resume = state.get("resume_text")
        if not resume and profile and state.get("route") == "resume_help":
            resume = f"{profile.get('headline', '')}\nSkills: {', '.join(profile.get('skills', []))}"
        try:
            jobs = await self.jobs.search(state["plan"].queries[:5], resume)
        except JobsUnavailable:
            return reply("I couldn't reach the Alumnx Jobs portal just now. Please try again in a minute, or browse "
                         "alumnx.com/jobs.", "jobs_unavailable", profile=state.get("new_profile"))
        return {"found_jobs": jobs}

    def rank_jobs(self, state: State) -> dict:
        progress("Comparing jobs with your profile")
        plan, profile = state["plan"], state.get("profile") or {}
        want = Criteria(
            skills=list(dict.fromkeys(profile.get("skills", []) + plan.skills)),
            roles=plan.roles or profile.get("roles", []),
            years=plan.years_experience if plan.years_experience is not None else profile.get("years_experience"),
            locations=plan.locations or profile.get("locations", []))
        ranked = rank(state["found_jobs"], want)
        if not ranked:
            return reply("I searched Alumnx Jobs but found nothing that fits well enough to recommend. Try naming another "
                         "role, skill or city, or browse alumnx.com/jobs.", "no_jobs", profile=state.get("new_profile"))
        return {"ranked": ranked}

    async def explain_jobs(self, state: State) -> dict:
        progress("Writing up your matches")
        ranked, profile = state["ranked"], state.get("profile") or {}
        details = [{"number": i, "title": r.job.title, "company": r.job.company, "location": r.job.location,
                    "description": r.job.description[:900], "matched_skills": r.matched, "gaps": r.gaps,
                    "match_percent": round(r.score * 100)} for i, r in enumerate(ranked, start=1)]
        intro, notes = "Here are the closest matches on Alumnx Jobs right now.", {}
        try:
            written = await self.llm.generate(
                state["log"], "Explain matches", self.model, prompts.EXPLAIN,
                f"{data_block('request', state['text'] or 'Find jobs that match my resume')}\n"
                f"{data_block('profile', profile or state['plan'].model_dump())}\n{data_block('jobs', details)}", JobReasons)
            intro = written.intro.strip() or intro
            notes = {n.number: n for n in written.jobs}
        except Exception as error:  # the ranked list is still useful without the prose
            print(f"explain_jobs failed: {type(error).__name__}")
        cards = []
        for i, r in enumerate(ranked, start=1):
            note = notes.get(i)
            cards.append({"title": r.job.title, "company": r.job.company, "location": r.job.location, "url": r.job.url,
                          "match": round(r.score * 100), "parts": {k: round(v * 100) for k, v in r.parts.items()},
                          "matched": r.matched[:6], "gaps": r.gaps,
                          "fit": plain(note.fit) if note else "", "advice": plain(note.advice) if note and r.gaps else ""})
        return reply(self._with_profile_note(state, intro), "jobs_shown", jobs=cards, profile=state.get("new_profile"))

    # Everything else

    async def profile_chat(self, state: State) -> dict:
        if not state.get("profile") and not state.get("last_jobs"):
            return reply("I don't have your profile yet. " + prompts.SEND_RESUME, "resume_requested")
        progress("Looking at your profile and matches")
        written = await self.llm.generate(
            state["log"], "Profile chat", self.model, prompts.PROFILE_CHAT,
            f"{chat_context(state)}\n{data_block('saved profile', state.get('profile') or 'none')}\n"
            f"{data_block('jobs shown', state.get('last_jobs') or 'none')}\n{data_block('question', state['question'])}", ShortReply)
        return reply(self._with_profile_note(state, written.reply), "answered")

    @staticmethod
    def _with_profile_note(state: State, text: str) -> str:
        """Say once per chat that an earlier resume is being used, so matches never seem to come from nowhere."""
        date = state.get("profile_date")
        note = prompts.PROFILE_NOTE.format(date=date)
        told = any(note[:45] in m["text"] or m.get("sent_resume") for m in state.get("history", []))
        return text if state.get("new_profile") or not state.get("profile") or not date or told else f"{note}\n\n{text}"

    def saved_data(self, state: State) -> dict:
        return reply(prompts.saved_data(state.get("profile") or {}, state.get("profile_date") or "an earlier day"), "saved_data")

    async def small_talk(self, state: State) -> dict:
        written = await self.llm.generate(state["log"], "Small talk", self.model, prompts.SMALL_TALK,
                                          f"{chat_context(state)}\n{data_block('latest message', state['text'])}", ShortReply)
        # This route skips the fact check, so it may not contain figures or links.
        safe = written.reply.strip() and not re.search(r"\d|https?:|www\.", written.reply)
        return reply(written.reply if safe else prompts.SMALL_TALK_FALLBACK, "small_talk")

    def ask_for_resume(self, state: State) -> dict:
        return reply(prompts.SEND_RESUME, "resume_requested")

    def clarify(self, state: State) -> dict:
        return reply(state["draft"].answer or "Could you tell me a little more about what you need?", "clarified")
