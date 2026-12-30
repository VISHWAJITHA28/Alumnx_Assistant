"""Merges, filters and scores jobs with a fixed formula. The model never decides the order.

score = 45% skills + 25% experience + 20% role + 10% location
Experience, role or location that the listing leaves out gets a middling value, so silence neither wins nor loses.
A listing that names no skills at all scores low on skills, so jobs that clearly match come first.
"""
import re
from dataclasses import dataclass, field, replace

from .jobs import Job

WEIGHTS = {"skills": 0.45, "experience": 0.25, "role": 0.20, "location": 0.10}
UNKNOWN = 0.5
FEW_SKILLS_LISTED = 0.4  # a little below the middle, so well-described matches win ties
NO_SKILLS_LISTED = 0.2
MIN_SCORE = 0.35
KEEP_AT_LEAST = 3

# Common skill -> the other ways it is written.
SKILLS: dict[str, tuple[str, ...]] = {
    "python": (), "java": (), "javascript": ("js",), "typescript": ("ts",), "go": ("golang",), "c++": ("cpp",),
    "c#": (".net", "dotnet"), "rust": (), "scala": (), "sql": (), "react": ("react.js", "reactjs"),
    "next.js": ("nextjs",), "node.js": ("nodejs", "node"), "angular": (), "vue": ("vue.js",), "html": (), "css": (),
    "fastapi": (), "django": (), "flask": (), "spring boot": ("spring",), "express": ("express.js",),
    "postgresql": ("postgres",), "mysql": (), "mongodb": ("mongo",), "redis": (), "kafka": (), "spark": ("pyspark",),
    "airflow": (), "snowflake": (), "dbt": (), "aws": ("amazon web services",), "azure": (),
    "gcp": ("google cloud",), "docker": (), "kubernetes": ("k8s",), "terraform": (), "ci/cd": ("cicd",),
    "machine learning": ("ml",), "deep learning": (), "nlp": ("natural language processing",),
    "computer vision": ("opencv",), "pytorch": (), "tensorflow": (), "scikit-learn": ("sklearn",), "pandas": (),
    "llm": ("llms", "llm apis", "large language models", "large language model", "openai", "openai api", "gemini api"),
    "generative ai": ("genai", "gen ai"), "rag": ("retrieval augmented generation", "retrieval-augmented generation"),
    "ai agents": ("agents", "agentic ai", "agentic"), "langchain": (), "langgraph": (), "crewai": (),
    "mcp": ("model context protocol",), "vector databases": ("vector database", "pinecone", "pgvector", "faiss", "chroma"),
    "fine-tuning": ("fine tuning",), "mlops": (), "statistics": (), "tableau": (), "power bi": (), "excel": (),
    "figma": (), "product management": (), "data science": (), "data analysis": ("data analytics",), "graphql": (),
    "rest apis": ("rest api", "rest", "restful apis"), "git": ("github",), "linux": (), "selenium": (),
}
ALIASES = {alias: name for name, others in SKILLS.items() for alias in (name, *others)}
AMBIGUOUS = {"go", "node", "rest", "spring", "express", "spark", "agents", "excel", "rust", "vue", "git", "ts", "js", "chroma"}

INDIA = {"india", "hyderabad", "bengaluru", "bangalore", "chennai", "pune", "mumbai", "delhi", "new delhi", "noida",
         "gurgaon", "gurugram", "kolkata", "ahmedabad", "kochi", "coimbatore", "vizag", "visakhapatnam", "jaipur",
         "indore", "trivandrum", "thiruvananthapuram", "telangana", "karnataka"}
ELSEWHERE = {"united states", "usa", "us", "canada", "united kingdom", "uk", "london", "germany", "berlin", "france",
             "paris", "ireland", "dublin", "netherlands", "amsterdam", "spain", "poland", "israel", "singapore", "japan",
             "tokyo", "united arab emirates", "australia", "sydney", "brazil", "mexico", "china", "uae", "dubai", "san francisco", "new york",
             "seattle", "redmond", "california", "europe"}
SAME_CITY = {"bangalore": "bengaluru", "gurgaon": "gurugram", "new delhi": "delhi", "visakhapatnam": "vizag",
             "trivandrum": "thiruvananthapuram"}

ROLE_WORDS = {"developer": "engineer", "dev": "engineer", "engineering": "engineer", "ml": "machine-learning",
              "sde": "software engineer", "swe": "software engineer", "fde": "forward deployed engineer",
              "genai": "ai", "scientist": "scientist"}
ROLE_NOISE = {"senior", "sr", "junior", "jr", "lead", "staff", "principal", "intern", "associate", "i", "ii", "iii",
              "the", "of", "and", "for", "a", "in", "remote", "founding"}


@dataclass
class Criteria:
    """What the person is looking for, from their profile and message."""
    skills: list[str] = field(default_factory=list)
    roles: list[str] = field(default_factory=list)
    years: float | None = None
    locations: list[str] = field(default_factory=list)


@dataclass
class RankedJob:
    job: Job
    score: float
    parts: dict[str, float]
    matched: list[str]
    gaps: list[str]


def canonical(skill: str) -> str:
    key = re.sub(r"\s+", " ", skill.strip().lower())
    return ALIASES.get(key, key)


UPPER = {"sql", "html", "css", "aws", "gcp", "nlp", "rag", "mcp", "ci/cd"}
SPELLED = {"llm": "LLMs", "javascript": "JavaScript", "typescript": "TypeScript", "fastapi": "FastAPI", "postgresql": "PostgreSQL",
           "mysql": "MySQL", "mongodb": "MongoDB", "pytorch": "PyTorch", "tensorflow": "TensorFlow", "langchain": "LangChain",
           "langgraph": "LangGraph", "crewai": "CrewAI", "mlops": "MLOps", "graphql": "GraphQL", "node.js": "Node.js",
           "next.js": "Next.js", "scikit-learn": "scikit-learn", "dbt": "dbt", "ai agents": "AI agents", "rest apis": "REST APIs",
           "generative ai": "Generative AI", "power bi": "Power BI"}


def display(skill: str, tags: list[str] = []) -> str:
    """How a skill is written for people. Matching always uses the lower-case form."""
    own = next((t for t in tags if t.lower() == skill and t != skill), None)
    if skill in SPELLED:
        return SPELLED[skill]
    if own and skill not in SKILLS:
        return own  # the listing's own spelling, such as RLHF
    return skill.upper() if skill in UPPER or len(skill) <= 2 else skill[:1].upper() + skill[1:]


def has_word(word: str, text: str) -> bool:
    return re.search(rf"(?<![\w+#.]){re.escape(word)}(?![\w+#])", text) is not None


def job_skills(job: Job) -> list[str]:
    """Skills the listing asks for: its tags, plus known skills named in the text."""
    found = {canonical(tag): None for tag in job.tags}
    found |= {canonical(q): None for q in job.found_by if canonical(q) in SKILLS}
    text = f"{job.title} {job.description}".lower()
    for alias, name in ALIASES.items():
        if alias not in AMBIGUOUS and has_word(alias, text):
            found[name] = None
    return list(found)


def score_skills(wanted: list[str], held: set[str]) -> tuple[float, list[str], list[str]]:
    matched = [s for s in wanted if s in held]
    gaps = [s for s in wanted if s not in held]
    if not held:
        return FEW_SKILLS_LISTED, matched, gaps
    if not wanted:
        return NO_SKILLS_LISTED, matched, gaps
    # A long wish list should not sink a good match, so eight matches count as full marks.
    score = min(1.0, len(matched) / min(len(wanted), 8))
    # One or two known skills are thin evidence, so pull the score back.
    trust = min(len(wanted) / 3, 1.0)
    return FEW_SKILLS_LISTED + (score - FEW_SKILLS_LISTED) * trust, matched, gaps


def years_wanted(job: Job) -> tuple[float, float] | None:
    text = f"{job.title}. {job.description}".lower()
    if m := re.search(r"(\d{1,2})\s*(?:-|–|to)\s*(\d{1,2})\s*\+?\s*(?:years|yrs)", text):
        return float(m[1]), float(m[2])
    if m := re.search(r"(\d{1,2})\s*\+?\s*(?:or more\s+)?(?:years|yrs)", text):
        return float(m[1]), float(m[1]) + 5
    if re.search(r"experience: (fresher|entry)", text):
        return 0.0, 1.0
    title = job.title.lower()
    for pattern, span in ((r"\bintern(ship)?\b", (0, 1)), (r"\b(junior|jr|fresher|freshers|trainee|graduate|entry)\b", (0, 2)),
                          (r"\b(principal|staff|director|head)\b", (8, 20)), (r"\b(senior|sr|lead)\b", (5, 12))):
        if re.search(pattern, title):
            return tuple(map(float, span))
    return None


def score_experience(job: Job, years: float | None) -> float:
    span = years_wanted(job)
    if span is None or years is None:
        return UNKNOWN
    if years >= 1 and re.search(r"\b(intern|internship|trainee)\b", job.title.lower()):
        return 0.1  # someone already working is rarely looking for an internship
    low, high = span
    if years < low:
        return max(0.0, 1 - (low - years) / 3)
    return max(0.3, 1 - (years - high) / 6) if years > high else 1.0


def role_tokens(text: str) -> set[str]:
    text = text.lower().replace("machine learning", "machine-learning")
    words = " ".join(ROLE_WORDS.get(w, w) for w in re.findall(r"[a-z][a-z-]*", text)).split()
    return {w for w in words if w not in ROLE_NOISE}


def score_role(job: Job, roles: list[str]) -> float:
    if not roles:
        return UNKNOWN
    title = role_tokens(job.title)
    return max((len(title & role_tokens(r)) / len(role_tokens(r)) for r in roles if role_tokens(r)), default=UNKNOWN)


def places(text: str) -> set[str]:
    text = text.lower()
    return {SAME_CITY.get(p, p) for p in INDIA | ELSEWHERE if has_word(p, text)}


def score_location(job: Job, wanted: list[str]) -> float:
    here, there = places(" ".join(wanted)), places(job.location)
    remote = "remote" in f"{job.location} {job.title}".lower() or "fully remote" in job.description.lower()
    wants_remote = any("remote" in w.lower() for w in wanted)
    if not there:
        return 1.0 if remote else UNKNOWN
    if not here:
        return 1.0 if wants_remote and remote else UNKNOWN
    if (here & there) - {"india"}:
        return 1.0
    if here & INDIA and there & INDIA:
        cities_known = here & (INDIA - {"india"}) and there & (INDIA - {"india"})
        return 0.5 if cities_known and not remote else 1.0
    return 0.0


def merge(jobs: list[Job]) -> list[Job]:
    """One entry per job. The same job often comes back from several searches, each with part of the detail."""
    by_url: dict[str, Job] = {}
    for job in jobs:
        kept = by_url.get(job.url)
        if kept is None:
            by_url[job.url] = replace(job, tags=list(job.tags), found_by=list(job.found_by))
            continue
        kept.company = kept.company or job.company
        kept.location = kept.location or job.location
        kept.description = max(kept.description, job.description, key=len)
        kept.tags = list(dict.fromkeys(kept.tags + job.tags))
        kept.found_by = list(dict.fromkeys(kept.found_by + job.found_by))
    # The same opening can also be posted twice under different links.
    unique: dict[str, Job] = {}
    for job in by_url.values():
        # Three or more identical skills under one title is a repost, even if the company is hidden.
        detail = " ".join(sorted(map(canonical, job.tags))) if len(job.tags) >= 3 else f"{job.company} {job.location}"
        same = re.sub(r"\W+", " ", f"{job.title} {detail}".lower()) if job.company else job.url
        kept = unique.setdefault(same, job)
        if kept.company.lower() == "confidential":
            unique[same] = job
    found = list(unique.values())
    return [job for job in found if not is_bare_copy(job, found)]


def is_bare_copy(job: Job, others: list[Job]) -> bool:
    """A listing without company or skills that repeats exactly one fuller listing: same title, place and experience."""
    if job.company or job.tags or not places(job.location):
        return False
    key = lambda j: (re.sub(r"\W+", " ", j.title.lower()).strip(), places(j.location), years_wanted(j))
    return sum(bool(other.company) and key(other) == key(job) for other in others) == 1


def rank(jobs: list[Job], want: Criteria, limit: int = 5) -> list[RankedJob]:
    held = {canonical(s) for s in want.skills}
    ranked = []
    for job in merge(jobs):
        skills, matched, gaps = score_skills(job_skills(job), held)
        parts = {"skills": skills, "experience": score_experience(job, want.years),
                 "role": score_role(job, want.roles), "location": score_location(job, want.locations)}
        total = sum(WEIGHTS[name] * value for name, value in parts.items())
        ranked.append(RankedJob(job, round(total, 3), parts, [display(s, job.tags) for s in matched],
                                [display(s, job.tags) for s in gaps[:4]] if held else []))
    ranked.sort(key=lambda r: (-r.score, -len(r.matched), not r.job.company, r.job.title))
    # Drop jobs in another country or far above the person's experience, unless little else is left.
    reachable = [r for r in ranked if r.parts["location"] > 0 and r.parts["experience"] > 0]
    pool = reachable if len(reachable) >= KEEP_AT_LEAST or not ranked else reachable + [r for r in ranked if r not in reachable]
    return [r for r in pool if r.score >= MIN_SCORE][:limit]
