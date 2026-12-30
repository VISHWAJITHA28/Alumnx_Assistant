"""Client for the Alumnx Jobs MCP server. Only the two search tools can ever be called."""
import asyncio
import json
import re
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Protocol

from mcp import Client

KEYWORD_TOOL = "search_jobs_by_keyword"
RESUME_TOOL = "search_jobs_by_resume"
ALLOWED_TOOLS = frozenset({KEYWORD_TOOL, RESUME_TOOL})  # post_job creates real listings, so it is not here

CACHE_SECONDS = 300
MAX_PARALLEL = 3
RESULTS_PER_SEARCH = 15


@dataclass
class Job:
    title: str
    url: str
    company: str = ""
    location: str = ""
    description: str = ""
    tags: list[str] = field(default_factory=list)
    posted: str = ""
    found_by: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


class JobSource(Protocol):
    async def search(self, queries: list[str], resume_text: str | None) -> list[Job]: ...


class JobsUnavailable(RuntimeError):
    pass


class McpJobs:
    def __init__(self, server: Any):
        self._server = server  # the personal URL, or an in-process server in tests
        self._cache: dict[str, tuple[float, list[Job]]] = {}

    async def search(self, queries: list[str], resume_text: str | None) -> list[Job]:
        """Run every search in parallel. One failing search does not lose the others."""
        now = time.monotonic()
        self._cache = {q: hit for q, hit in self._cache.items() if now - hit[0] < CACHE_SECONDS}
        queries = list(dict.fromkeys(q.strip().lower() for q in queries if q.strip()))
        jobs = [job for q in queries if q in self._cache for job in self._cache[q][1]]
        pending = [(KEYWORD_TOOL, q) for q in queries if q not in self._cache]
        if resume_text:
            pending.append((RESUME_TOOL, resume_text))
        if not pending:
            return jobs

        gate = asyncio.Semaphore(MAX_PARALLEL)
        failures = 0
        try:
            async with Client(self._server, read_timeout_seconds=40) as client:
                tools = {t.name: t for t in (await client.list_tools()).tools if t.name in ALLOWED_TOOLS}

                async def run(name: str, text: str) -> list[Job]:
                    async with gate:
                        return await self._call(client, tools, name, text)

                results = await asyncio.gather(*(run(*p) for p in pending), return_exceptions=True)
            for (name, text), result in zip(pending, results):
                if isinstance(result, BaseException):
                    failures += 1
                    print(f"jobs: {name} failed: {type(result).__name__}")  # never log the URL or resume
                    continue
                jobs += result
                if name == KEYWORD_TOOL:
                    self._cache[text] = (now, result)
        except Exception as error:
            # The error text can contain the personal link, so it is not passed on.
            raise JobsUnavailable(type(error).__name__) from None
        if failures == len(pending) and not jobs:
            raise JobsUnavailable("every search failed")
        return jobs

    @staticmethod
    async def _call(client: Client, tools: dict, name: str, text: str) -> list[Job]:
        if name not in ALLOWED_TOOLS:
            raise PermissionError(f"{name} is not an allowed tool")
        if name not in tools:
            raise JobsUnavailable(f"{name} is not offered by the server")
        schema = tools[name].input_schema
        arguments: dict[str, Any] = {text_argument(schema): text}
        if "topN" in schema.get("properties", {}):
            arguments["topN"] = RESULTS_PER_SEARCH
        result = await client.call_tool(name, arguments)
        if result.is_error:
            raise JobsUnavailable(f"{name} returned an error")
        jobs = parse_jobs(result.structured_content, [getattr(c, "text", "") for c in result.content])
        if name == KEYWORD_TOOL:
            for job in jobs:
                job.found_by.append(text)  # keyword results list no skills, so the match itself is evidence
        return jobs


def text_argument(schema: dict) -> str:
    """Find which argument takes the search text, using the schema the server publishes."""
    properties = schema.get("properties", {})
    strings = [k for k, v in properties.items()
               if v.get("type") == "string" or any(o.get("type") == "string" for o in v.get("anyOf", []))]
    required = [k for k in strings if k in schema.get("required", [])]
    if not strings:
        raise JobsUnavailable("the search tool takes no text argument")
    hints = ("resume", "text", "keyword", "query", "skill")
    ordered = required or strings
    return next((k for k in ordered if any(h in k.lower() for h in hints)), ordered[0])


FIELDS = {
    "title": ("title", "job_title", "jobtitle", "role", "position", "name"),
    "url": ("url", "link", "job_url", "job_link", "joburl", "joblink", "portal_link", "apply_url", "apply_link", "href"),
    "company": ("company", "company_name", "companyname", "organization", "organisation", "employer"),
    "location": ("location", "locations", "job_location", "city"),
    "description": ("description", "job_description", "jobdescription", "summary", "details", "snippet"),
    "tags": ("skills", "tags", "required_skills", "requiredskills", "matched_skills", "tech_stack"),
    "posted": ("posted", "posted_at", "posted_on", "posted_date", "createdat", "created_at", "date"),
}


def parse_jobs(structured: Any, texts: list[str]) -> list[Job]:
    jobs = _walk(structured)
    for text in texts if not jobs else []:
        try:
            jobs += _walk(json.loads(text))
        except (json.JSONDecodeError, TypeError):
            jobs += _from_text(text)
    return jobs


def _walk(node: Any) -> list[Job]:
    """Find job records wherever they sit in the response."""
    if isinstance(node, list):
        return [job for item in node for job in _walk(item)]
    if isinstance(node, str) and node.lstrip()[:1] in ("{", "["):
        try:
            return _walk(json.loads(node))
        except json.JSONDecodeError:
            return []
    if isinstance(node, str) and "http" in node:
        return _from_text(node)
    if not isinstance(node, dict):
        return []
    lowered = {k.lower(): v for k, v in node.items()}
    values = {name: next((lowered[a] for a in aliases if lowered.get(a)), None) for name, aliases in FIELDS.items()}
    if values["title"] and is_link(values["url"]):
        tags = values["tags"] or []
        if isinstance(tags, str):
            tags = re.split(r"[,;|]", tags)
        return [Job(title=_flat(values["title"]), url=values["url"].strip(), company=_flat(values["company"]),
                    location=_flat(values["location"]), description=_flat(values["description"])[:4000],
                    tags=[_flat(t) for t in tags if _flat(t)], posted=_flat(values["posted"]))]
    return [job for value in node.values() if isinstance(value, (dict, list, str)) for job in _walk(value)]


def is_link(value: Any) -> bool:
    return isinstance(value, str) and bool(re.match(r"https?://[^\s<>\"]+$", value.strip()))


def _flat(value: Any) -> str:
    if isinstance(value, dict):
        value = value.get("name") or value.get("title") or ""
    if isinstance(value, list):
        value = ", ".join(_flat(v) for v in value)
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _labels(lines: list[str]) -> dict[str, str]:
    """Read "Mode: office | Location: Pune, India | India | Experience: 5-8 yrs". A part without a label continues the last one."""
    found: dict[str, list[str]] = {}
    for line in lines:
        last = None
        for part in line.split(" | "):
            if match := re.match(r"([A-Za-z ]{3,20}):\s*(.+)", part.strip()):
                last = match[1].lower()
                found.setdefault(last, []).append(match[2].strip())
            elif last and part.strip():
                found[last].append(part.strip())
    return {label: ", ".join(dict.fromkeys(values)) for label, values in found.items()}


def _from_text(text: str) -> list[Job]:
    """The format Alumnx Jobs uses today: a numbered list, with labelled details under each title."""
    jobs = []
    for block in re.split(r"\n\s*\n|\n(?=\d+[.)] )", text):
        link = re.search(r"https?://[^\s)>\]\"]+", block)
        if not link:
            continue
        lines = [re.sub(r"[*#`]|^\s*(?:\d+[.)]|-)\s+", "", line).strip() for line in block.splitlines() if line.strip()]
        details = _labels(lines[1:])
        title = details.get("title") or re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", lines[0])
        company = details.get("company", "")
        # The bold part is the title; what follows "at" is the company.
        if not company and (match := re.match(r"(.+) at (.+)", title)):
            title, company = match[1], match[2]
        location = details.get("location", "")
        if location.endswith(", India, India"):
            location = location.removesuffix(", India")
        if details.get("mode", "").lower() == "remote" and "remote" not in location.lower():
            location = f"{location}, Remote" if location else "Remote"
        facts = [f"{label.capitalize()}: {value}" for label, value in details.items() if label not in ("apply", "title", "company")]
        tags = [t.strip() for t in (details.get("skills") or details.get("tags") or "").split(",") if t.strip()]
        jobs.append(Job(title=title.strip(), url=link[0].rstrip(".,"), company=company.strip(), location=location,
                        description=". ".join(facts)[:4000], tags=tags))
    return jobs
