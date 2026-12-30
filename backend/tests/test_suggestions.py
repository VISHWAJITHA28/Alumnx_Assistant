import re

from app.kb import load_sections
from app.suggestions import BEST_JOB, CAREER, FIND_JOBS, HUNT, MATCH_RESUME, NEXT, PROGRAMS, Q, suggest

SECTIONS = load_sections()
HEADINGS = {s.title.split(" > ")[-1]: s for s in SECTIONS.values()}
TEXTS = {q.text for q in Q.values()}


def run(text="q", outcome="answered", answer="", source=None, **state):
    sources = [{"id": HEADINGS[source].id, "title": source}] if source else []
    return suggest({"text": text, "reply": {"text": answer, "outcome": outcome, "sources": sources}, **state})


def test_every_question_is_answered_by_the_section_it_names():
    for name, q in Q.items():
        section = HEADINGS[q.section]
        assert re.search(q.known, section.text.replace("**", ""), re.I), name


def test_every_link_leads_to_a_real_question_and_section():
    chapters = {s.title.split(".")[0] for s in SECTIONS.values()}
    assert all(key in HEADINGS or key in chapters for key in NEXT)
    assert all(name in Q for names in (*NEXT.values(), PROGRAMS, CAREER, HUNT) for name in names)


def test_two_about_the_reply_and_two_about_the_programs_for_every_section():
    for heading in HEADINGS:
        s = run(source=heading)
        assert len(s["related"]) == len(s["programs"]) == 2, heading
        assert len({*s["related"], *s["programs"]}) == 4, heading


def test_what_the_chat_already_covered_is_not_suggested():
    asked = run("How much does the AI FDE Accelerator cost?", answer="**₹20,060** including GST", source="3. Our programs and curriculum")
    assert Q["fees"].text not in asked["related"] + asked["programs"]
    history = [{"role": "user", "text": "when is it?"}, {"role": "assistant", "text": "It starts on 18 Jan."}]
    for n in range(8):
        assert Q["dates"].text not in run("x" * n, history=history)["programs"]


def test_job_replies_lead_to_job_questions():
    assert BEST_JOB in run(outcome="jobs_shown")["related"]
    assert FIND_JOBS in run(outcome="answered", route="profile_chat", profile={"skills": ["Python"]})["related"]
    assert MATCH_RESUME in run("hi", outcome="small_talk")["related"]


def test_none_while_the_assistant_waits_for_something_specific():
    assert run(outcome="clarified") == run(outcome="file_problem") == {}


def test_an_unanswered_question_still_gets_suggestions():
    s = run(outcome="not_in_kb", sections=[HEADINGS["Prizes"]])
    assert s["related"] and all(q in TEXTS for q in s["related"] + s["programs"])
