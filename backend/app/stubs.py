"""Stand-ins used when STUB_MODE=true, so the app can be worked on without keys.

These are simple keyword rules, not a model. Never use them for a real deployment.
"""
import asyncio
import re

from .jobs import Job
from .kb import load_sections
from .llm import Usage, UsageLog
from .schemas import *  # noqa: F403
from .ranking import SKILLS, has_word


DELAY = 0.4  # seconds, so that progress is visible in the UI


def tagged(prompt: str, name: str) -> str:
    match = re.search(rf'<data name="{name}">\n(.*?)\n</data>', prompt, re.S)
    return match[1] if match else ""


class StubLLM:
    async def generate(self, log: UsageLog, stage: str, model: str, system: str, prompt: str, schema):
        await asyncio.sleep(DELAY)
        result = getattr(self, "_" + schema.__name__)(prompt)
        log.calls.append(Usage(stage, model, input_tokens=(len(system) + len(prompt)) // 4, output_tokens=len(result.model_dump_json()) // 4))
        return result

    def _RouteChoice(self, prompt):
        text = tagged(prompt, "latest message")
        low = text.lower()
        rules = [("profile_chat", r"highlight|my profile|these (jobs|roles)", "Jobs and resume"), ("resume_help", r"\bresume\b|\bcv\b", "Jobs and resume"),
                 ("job_search", r"\bjobs?\b|openings|vacanc", "Jobs and resume"), ("small_talk", r"^(hi|hello|hey|thanks|thank you)\b|weather|joke", "Other"),
                 ("alumnx", r"fee|cost|price|program|refund", "Programs and fees"), ("alumnx", r"when|date|start|time", "Dates and schedule"),
                 ("alumnx", r"hunt|prize", "Talent Hunt"), ("alumnx", r"career|role|interview", "Career advice")]
        route, kind = next(((r, k) for r, p, k in rules if re.search(p, low)), ("alumnx", "About Alumnx"))
        return RouteChoice(route=route, question_type=kind, standalone_question=text)

    def _KBAnswer(self, prompt):
        words = {w for w in re.findall(r"[a-z]{3,}", tagged(prompt, "question").lower())} - {"the", "what", "are", "does", "for", "how", "you", "about", "when", "which", "can", "tell", "alumnx", "labs"}
        lines = [(sum(w in line.lower() for w in words), s.id, line) for s in load_sections().values() if f"[{s.id}]" in prompt for line in s.text.splitlines() if len(line) > 25]
        score, section, line = max(lines, key=lambda x: x[0], default=(0, "", ""))
        if not words or score < max(1, len(words) / 2):
            return KBAnswer(evidence=[], found=False, answer="", missing_topic=" ".join(sorted(words))[:60])
        return KBAnswer(evidence=[Evidence(section_id=section, quote=line)], found=True, answer=re.sub(r"\s*\|\s*", " ", line).strip("* "))

    def _ShortReply(self, prompt):
        return ShortReply(reply="Hello! I can help with Alumnx programs, AI careers, or finding jobs from your resume.")

    def _SkillsProfile(self, prompt):
        text = tagged(prompt, "resume").lower()
        years = re.search(r"(\d+(?:\.\d)?)\+? years", text)
        return SkillsProfile(headline="Software engineer moving into AI", years_experience=float(years[1]) if years else None, roles=["AI Engineer", "Backend Engineer"],
                             skills=[s for s in SKILLS if has_word(s, text)], qualifications=["B.Tech"] if "b.tech" in text else [], locations=["Hyderabad"] if "hyderabad" in text else [])

    def _SearchPlan(self, prompt):
        low = tagged(prompt, "latest message").lower()
        skills = [s for s in SKILLS if has_word(s, low)]
        return SearchPlan(queries=["AI Engineer", *skills[:2], "Python"], roles=["AI Engineer"], skills=skills, years_experience=None, locations=["Hyderabad"] if "hyderabad" in low else [])

    def _JobReasons(self, prompt):
        numbers = [int(n) for n in re.findall(r'"number": (\d+)', prompt)]
        return JobReasons(intro="These sample jobs line up best with your skills.", jobs=[JobReason(number=n, fit="Your listed skills overlap with what this role asks for.", advice="Add a small project that covers the first gap.") for n in numbers])

    def _Summary(self, prompt):
        return Summary(summary="The user asked about Alumnx programs and jobs.")

    def _SentimentResult(self, prompt):
        low = prompt.lower()
        if re.search(r"thanks|great|perfect", low):
            return SentimentResult(sentiment="happy", reason="The user thanked the assistant.")
        if "rather not guess" in low:
            return SentimentResult(sentiment="not_happy", reason="The question went unanswered.")
        return SentimentResult(sentiment="neutral", reason="No clear sign either way.")


SAMPLE_JOBS = [
    Job("AI Engineer (sample)", "https://example.com/jobs/1", "Sample Co", "India", "Build LLM agents with Python and FastAPI. 2-5 years of experience.", ["Python", "LLM APIs", "RAG"]),
    Job("Backend Engineer (sample)", "https://example.com/jobs/2", "Example Labs", "Hyderabad, India", "Python services on AWS with Docker and PostgreSQL. 3+ years.", ["Python", "AWS", "Docker", "PostgreSQL"]),
    Job("Senior ML Engineer (sample)", "https://example.com/jobs/3", "Demo AI", "Bengaluru, India", "Train and serve models with PyTorch and Kubernetes.", ["PyTorch", "Kubernetes", "MLOps"]),
    Job("Product Manager (sample)", "https://example.com/jobs/4", "Placeholder Inc", "United States", "Own the roadmap for AI products.", ["Product Management"]),
    Job("React Developer (sample)", "https://example.com/jobs/5", "Mock Studio", "Remote, India", "React and TypeScript front ends. 1-3 years.", ["React", "TypeScript"]),
]


class StubJobs:
    async def search(self, queries, resume_text):
        await asyncio.sleep(DELAY)
        return SAMPLE_JOBS
