import json

import pytest
from mcp.server import MCPServer

from app.jobs import ALLOWED_TOOLS, Job, JobsUnavailable, McpJobs, parse_jobs
from app.ranking import Criteria, rank, years_wanted


def server(calls, broken=()):
    s = MCPServer("jobs")

    @s.tool()
    def search_jobs_by_keyword(keyword: str) -> str:
        calls.append(("keyword", keyword))
        if keyword in broken:
            raise RuntimeError("portal down")
        return json.dumps({"jobs": [{"title": f"{keyword} role", "company": "A", "job_url": f"https://alumnx.com/jobs/{keyword.replace(' ', '-')}"}]})

    @s.tool()
    def search_jobs_by_resume(resume_text: str, limit: int = 10) -> str:
        calls.append(("resume", resume_text))
        return json.dumps([{"job_title": "AI Engineer", "company_name": "B", "link": "https://alumnx.com/jobs/9", "skills": ["Python"]}])

    @s.tool()
    def post_job(title: str) -> str:
        calls.append(("post", title))
        return "posted"

    return s


async def test_searches_both_tools_and_never_posts():
    calls = []
    jobs = await McpJobs(server(calls)).search(["python", "react"], "my resume")
    assert {j.title for j in jobs} == {"python role", "react role", "AI Engineer"}
    assert sorted(k for k, _ in calls) == ["keyword", "keyword", "resume"]
    assert "post_job" not in ALLOWED_TOOLS


async def test_repeat_searches_are_cached_and_one_failure_is_survived():
    calls = []
    client = McpJobs(server(calls, broken=("react",)))
    assert len(await client.search(["python", "react"], None)) == 1
    await client.search(["python"], None)
    assert calls.count(("keyword", "python")) == 1


async def test_total_failure_is_reported():
    with pytest.raises(JobsUnavailable):
        await McpJobs(server([], broken=("react",))).search(["react"], None)


def test_parses_plain_text_and_drops_jobs_without_links():
    text = "1. **AI Engineer** at Acme\nLocation: Hyderabad\nhttps://alumnx.com/jobs/1\n\n2. Data Analyst at Beta\nLocation: Pune"
    jobs = parse_jobs(None, [text])
    assert [(j.title, j.company, j.location) for j in jobs] == [("AI Engineer", "Acme", "Hyderabad")]
    assert parse_jobs({"jobs": [{"title": "x", "url": "javascript:alert(1)"}]}, []) == []


WANT = Criteria(skills=["Python", "FastAPI", "LLMs", "Docker"], roles=["AI Engineer"], years=3, locations=["Hyderabad, India"])


def job(title, location="India", description="", tags=(), n=[0]):
    n[0] += 1
    return Job(title, f"https://alumnx.com/jobs/{n[0]}", f"Co{n[0]}", location, description, list(tags))


def test_best_fit_comes_first_and_gaps_are_listed():
    good = job("AI Engineer", "Hyderabad", "2-5 years", ["Python", "LLM APIs", "Kubernetes"])
    weak = job("Data Scientist", "Pune", "", ["R", "Statistics"])
    top = rank([weak, good], WANT)[0]
    assert top.job == good and top.gaps == ["Kubernetes"] and set(top.matched) == {"Python", "LLMs"}


def test_other_countries_and_far_too_senior_jobs_are_dropped():
    fine = [job("AI Engineer", d) for d in ("Hyderabad", "India", "Pune")]
    abroad = job("AI Engineer", "United States", "", ["Python"])
    senior = job("Principal AI Engineer", "India", "12+ years", ["Python"])
    assert {r.job.title for r in rank(fine + [abroad, senior], WANT)} == {"AI Engineer"}
    assert abroad not in [r.job for r in rank(fine + [abroad, senior], WANT)]


def test_reads_the_real_portal_format():
    keyword = """Here are jobs matching "React":

1. **AI-Native Engineering Lead**
   Mode: office | Location: Pune, India | India | Experience: 5-8 yrs
   Apply: https://alumnx.com/jobs/789ce61e

2. **Engineer Intern**
   Mode: remote | Location: Hyderabad, India | Experience: Fresher
   Apply: https://alumnx.com/jobs/32090039"""
    resume = """1. **AI Automation Engineer** at DataBeat
   Experience: 0-3 yrs | Location: Hyderabad, India | India | Skills: Python, SQL, LangChain
   Apply: https://alumnx.com/jobs/7896e8d9"""
    lead, intern = parse_jobs(None, [keyword])
    assert (lead.location, years_wanted(lead)) == ("Pune, India", (5, 8))
    assert (intern.location, years_wanted(intern)) == ("Hyderabad, India, Remote", (0, 1))
    [job] = parse_jobs(None, [resume])
    assert (job.title, job.company, job.tags) == ("AI Automation Engineer", "DataBeat", ["Python", "SQL", "LangChain"])


def test_same_city_beats_another_city_and_details_are_combined():
    near, far = job("AI Engineer", "Hyderabad, India"), job("AI Engineer", "Pune, India")
    assert rank([far, near], WANT)[0].job.url == near.url
    a = Job("AI Engineer", "https://alumnx.com/jobs/1", "", "India", found_by=["docker"])
    b = Job("AI Engineer", "https://alumnx.com/jobs/1", "Acme", "", tags=["Python"])
    [only] = rank([a, b], WANT)
    assert only.job.company == "Acme" and set(only.matched) == {"Python", "Docker"}


def test_duplicates_are_merged():
    a = Job("AI Engineer", "https://alumnx.com/jobs/1", "Acme", "India")
    b = Job("AI Engineer", "https://alumnx.com/jobs/1", "Acme", "India", "Python work", ["Python"])
    assert [(r.job.url, r.job.tags) for r in rank([a, b], WANT)] == [(b.url, ["Python"])]


def test_reposts_under_a_hidden_company_are_merged_and_spelling_is_kept():
    tags = ["Python", "PyTorch", "RLHF"]
    hidden = Job("AI Engineer", "https://alumnx.com/jobs/1", "Confidential", "India", tags=tags)
    named = Job("AI Engineer", "https://alumnx.com/jobs/2", "Whitetable AI", "India", tags=tags)
    [only] = rank([hidden, named], WANT)
    assert only.job.company == "Whitetable AI" and only.gaps == ["PyTorch", "RLHF"]


def test_a_listing_without_skills_ranks_below_a_clear_match():
    bare = Job("AI Engineer", "https://alumnx.com/jobs/1", "", "Hyderabad", "Experience: 1-5 yrs")
    clear = Job("AI Engineer", "https://alumnx.com/jobs/2", "Acme", "Hyderabad", "2-5 years", ["Python", "LLM APIs", "Kubernetes", "Go", "Rust"])
    assert [r.job.url for r in rank([bare, clear], WANT)] == [clear.url, bare.url]


def test_a_bare_copy_of_a_named_listing_is_dropped_only_when_it_is_clearly_the_same():
    def bare(place="Hyderabad, India", years="0-4 yrs"):
        return Job("AI Engineer", "https://alumnx.com/jobs/1", "", place, f"Experience: {years}")
    named = Job("AI Engineer", "https://alumnx.com/jobs/2", "Heizen", "Hyderabad, India", "Experience: 0-4 yrs", ["Python", "SQL"])
    other = Job("AI Engineer", "https://alumnx.com/jobs/3", "Acme", "Hyderabad, India", "Experience: 0-4 yrs", ["Python", "AWS"])
    assert [r.job.company for r in rank([bare(), named], WANT)] == ["Heizen"]
    assert len(rank([bare(place="Pune, India"), named], WANT)) == 2
    assert len(rank([bare(years="5-8 yrs"), named], WANT)) == 2
    assert len(rank([bare(), named, other], WANT)) == 3  # it could be either, so it stays
