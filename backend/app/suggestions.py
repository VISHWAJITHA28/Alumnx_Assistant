"""Follow-up questions shown under a reply: two about the reply, two about the programs.

They are written by hand and chosen by plain code, so they cost nothing and the Knowledge Base can answer every one of them.
"""
import re
from dataclasses import dataclass

from .kb import load_sections


@dataclass(frozen=True)
class Question:
    text: str
    section: str  # the heading that answers it
    known: str  # wording that shows the chat has already covered it


Q = {
    # Programs
    "fees": Question("How much does the AI FDE Accelerator cost?", "3. Our programs and curriculum", r"20,060|25,000"),
    "dates": Question("When does the next Accelerator batch start?", "3.1 AI FDE Accelerator", r"18(th)? Jan|Jan(uary)? 18"),
    "plans": Question("What's the difference between the two Accelerator plans?", "The two plans", r"mock interviews"),
    "build": Question("What projects will I build in the Accelerator?", "1. Practical projects and hands-on experience", r"eCommerce chatbot|MCP toolbox"),
    "curriculum": Question("What will I learn each week in the Accelerator?", "Curriculum, week by week", r"Week 4|Retrieval-Augmented Generation \(RAG\)"),
    "placement": Question("How does placement support work?", "2. Placement support by Vijender for deserving candidates", r"deserving candidates"),
    "mentorship": Question("What does the Personalised AI Mentorship include?", "What is included", r"implementation roadmap|priority support"),
    "week": Question("What does a typical week in the Accelerator look like?", "How the week works", r"TA support|7:30"),
    "experience": Question("Do I need AI experience to join the Accelerator?", "3.1 AI FDE Accelerator", r"prior AI"),
    "hours": Question("How many hours a day does the Accelerator need?", "How the week works", r"4 to 5 hours|4-5 hours"),
    "mentorship_for": Question("Who is the Personalised AI Mentorship for?", "Who it is for", r"CXOs"),
    # Alumnx
    "founder": Question("What is Vijender's background?", "Background", r"IIT Guwahati|HighRadius"),
    "own_projects": Question("What AI projects has Alumnx built?", "5. Projects and success stories", r"drone|capacitor"),
    "alumni": Question("Where do your alumni work now?", "5.6 Success stories", r"DataBeat|EPAM|Tradl"),
    "companies": Question("Do you run AI training for companies?", "What we do", r"workshops for companies|corporate AI training"),
    # Careers
    "fde": Question("What does a Forward Deployed Engineer do?", "4.2 What is an FDE and why it is a strong path", r"works? directly with (a )?customer|customer’s real workflows"),
    "roles": Question("Which AI role suits a software engineer best?", "4.1 Know the roles", r"fastest path"),
    "roadmap": Question("How can a software engineer move into AI?", "4.3 A practical roadmap for software engineers", r"LLM APIs[\s\S]*RAG[\s\S]*(evaluation|MCP)"),
    "portfolio": Question("What kind of projects get me noticed by hiring managers?", "4.4 Projects that get you noticed", r"real problem"),
    "full_time": Question("How can I learn AI while working full time?", "4.5 Learning while working full time", r"60 to 90|60-90"),
    "interviews": Question("How should I prepare for AI interviews?", "4.6 Interview preparation", r"system design"),
    "mistakes": Question("What mistakes should I avoid when moving into AI?", "4.7 Common mistakes", r"tutorial hopping"),
    # Talent Hunt
    "prizes": Question("What can I win in the FDE Talent Hunt?", "Prizes", r"2-month|Ranks? 1"),
    "hunt": Question("How does the FDE Talent Hunt work?", "How to participate", r"registration form"),
    "submit": Question("What do I need to submit for the FDE Talent Hunt?", "Deliverables", r"GitHub repository"),
    "hunt_support": Question("What help do participants get during the Talent Hunt?", "Mentoring during the hunt", r"touchpoint"),
}
PROGRAMS = ("fees", "dates", "plans", "build", "curriculum", "placement", "mentorship", "week")
CAREER = ("roadmap", "fde", "interviews", "portfolio")
HUNT = ("prizes", "submit", "hunt_support", "hunt", "fde")

# What a reader of each section is likely to ask next, closest first. A chapter number covers its sub-sections too.
NEXT = {
    "1": ("own_projects", "founder", "alumni", "companies"),
    "2": ("founder", "alumni", "own_projects", "placement"),
    "3": ("plans", "experience", "hours", "week"),
    "How the week works": ("hours", "build", "full_time", "curriculum"),
    "Curriculum, week by week": ("build", "experience", "hours", "week"),
    "What you will be able to do": ("curriculum", "build", "experience"),
    "The two plans": ("placement", "alumni", "plans", "hours"),
    "3.2 Personalised AI Mentorship for Senior Professionals": ("mentorship_for", "mentorship", "founder"),
    "What is included": ("mentorship_for", "founder", "companies"),
    "Who it is for": ("mentorship", "founder", "companies"),
    "1. Practical projects and hands-on experience": ("curriculum", "own_projects", "portfolio"),
    "2. Placement support by Vijender for deserving candidates": ("alumni", "plans", "interviews"),
    "4": CAREER,
    "4.1 Know the roles": ("fde", "roadmap", "interviews"),
    "4.2 What is an FDE and why it is a strong path": ("roles", "roadmap", "interviews"),
    "4.3 A practical roadmap for software engineers": ("portfolio", "full_time", "mistakes", "interviews"),
    "4.4 Projects that get you noticed": ("interviews", "own_projects", "mistakes"),
    "4.5 Learning while working full time": ("hours", "roadmap", "mistakes"),
    "4.6 Interview preparation": ("portfolio", "mistakes", "placement"),
    "4.7 Common mistakes": ("roadmap", "portfolio", "interviews"),
    "5": ("build", "alumni", "own_projects", "portfolio"),
    "5.6 Success stories": ("placement", "build", "interviews"),
    "6": HUNT,
}

BEST_JOB = "Which of these jobs suits me best?"
HIGHLIGHT = "Which skills should I highlight for these jobs?"
FIND_JOBS = "Can you find jobs that match my saved profile?"
MATCH_RESUME = "Can you match my resume to jobs?"
SILENT = ("clarified", "file_problem")  # the assistant is waiting for something specific


def suggest(state: dict) -> dict[str, list[str]]:
    """`state` is the finished agent run."""
    reply, history = state["reply"], state.get("history", [])
    if reply["outcome"] in SILENT:
        return {}
    asked = {_same(t) for t in [state.get("text", ""), state.get("question", ""), *(m["text"] for m in history if m["role"] == "user")]}
    told = "\n".join([reply["text"], *(m["text"] for m in history if m["role"] == "assistant")]).replace("**", "")
    chosen: list[str] = []

    def pick(names) -> list[str]:
        """The first two that are new to this chat. A name is a key of Q, or a ready question."""
        new = []
        for name in names:
            q = Q.get(name)
            text = q.text if q else name
            if len(new) < 2 and text not in chosen and _same(text) not in asked and not (q and re.search(q.known, told, re.I)):
                new.append(text)
                chosen.append(text)
        return new

    related = pick(_related(state))
    turn = len(history) + len(state.get("text", ""))  # moves the starting point, so the same two don't come up every time
    start = turn % len(PROGRAMS)
    programs = pick(PROGRAMS[start:] + PROGRAMS[:start])
    return {k: v for k, v in (("related", related), ("programs", programs)) if v}


def _same(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()


def _related(state: dict) -> list[str]:
    reply = state["reply"]
    outcome, route = reply["outcome"], state.get("route")
    if outcome == "jobs_shown":
        return [BEST_JOB, HIGHLIGHT, "interviews"]
    if route == "profile_chat":
        return [*([BEST_JOB, HIGHLIGHT] if state.get("last_jobs") else [FIND_JOBS]), "interviews", "portfolio"]
    if outcome in ("small_talk", "saved_data"):
        return [FIND_JOBS if state.get("profile") else MATCH_RESUME, *CAREER]
    ids = [s["id"] for s in reply.get("sources") or []] or [s.id for s in state.get("sections", [])[:2]]
    sections = load_sections()
    names: list[str] = []
    for title in (sections[i].title for i in ids):
        chapter, heading = title.split(".")[0], title.split(" > ")[-1]
        names += NEXT.get(heading) or NEXT.get(chapter, ())
    return [*names, *CAREER]
