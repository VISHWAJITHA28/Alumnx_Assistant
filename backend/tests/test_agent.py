from app.agent import Agent
from app.config import Settings
from app.llm import UsageLog
from app.retrieval import Retriever
from app.schemas import Evidence, KBAnswer, QuestionType, RouteChoice, ShortReply
from app.stubs import StubJobs

GOOD = KBAnswer(evidence=[Evidence(section_id="S5", quote="support@alumnx.com")], found=True, answer="Write to support@alumnx.com.")
WRONG = KBAnswer(evidence=[Evidence(section_id="S5", quote="support@alumnx.com")], found=True, answer="The fee is ₹9,999.")
MISSING = KBAnswer(evidence=[], found=False, answer="", missing_topic="Refund policy")


class Scripted:
    def __init__(self, route, *replies):
        self.replies, self.prompts = [RouteChoice(route=route, question_type=QuestionType.PROGRAMS, standalone_question="How do I contact you by email?"), *replies], []

    async def generate(self, log, stage, model, system, prompt, schema):
        self.prompts.append(prompt)
        return self.replies.pop(0)


async def run(llm, **state):
    result = await Agent(llm, StubJobs(), Retriever(None), Settings(_env_file=None)).graph.ainvoke({"text": "q", "log": UsageLog(), **state})
    assert not llm.replies, "every scripted reply should be used"
    return result["reply"]


async def test_checked_answer_is_sent_with_sources():
    reply = await run(Scripted("alumnx", GOOD))
    assert reply["outcome"] == "answered" and reply["sources"] == [{"id": "S5", "title": "Contact"}]


async def test_failed_check_is_retried_with_the_reason():
    llm = Scripted("alumnx", WRONG, GOOD)
    assert (await run(llm))["outcome"] == "answered"
    assert '"9999" is not in any quote' in llm.prompts[-1]


async def test_two_failures_never_show_the_wrong_fee():
    reply = await run(Scripted("alumnx", WRONG, WRONG))
    assert reply["outcome"] == "check_failed" and "9,999" not in reply["text"]


async def test_a_missing_answer_gets_one_wider_look():
    assert (await run(Scripted("alumnx", MISSING, GOOD)))["outcome"] == "answered"
    llm = Scripted("alumnx", MISSING, MISSING)
    reply = await run(llm)
    assert llm.prompts[1].count("\n[S") <= 5 and len(llm.prompts) == 3  # one route call, then exactly two looks
    assert (reply["outcome"], reply["gap_topic"]) == ("not_in_kb", "Refund policy")


async def test_small_talk_cannot_state_figures():
    assert "50" not in (await run(Scripted("small_talk", ShortReply(reply="Hi! We have 50 courses."))))["text"]


async def test_resume_help_without_a_file_asks_for_one():
    assert (await run(Scripted("resume_help")))["outcome"] == "resume_requested"


async def test_a_partial_answer_looks_wider_and_is_kept_if_nothing_better_turns_up():
    partial = GOOD.model_copy(update={"missing_topic": "Office hours"})
    full = GOOD.model_copy(update={"answer": "Email support@alumnx.com any time."})
    assert (await run(Scripted("alumnx", partial, full)))["text"] == full.answer
    reply = await run(Scripted("alumnx", partial, MISSING))
    assert (reply["outcome"], reply["text"], reply["gap_topic"]) == ("answered", GOOD.answer, "Office hours")


async def test_the_source_of_a_saved_profile_is_explained():
    profile = {"headline": "AI Engineer", "skills": ["Python"]}
    reply = await run(Scripted("saved_data"), profile=profile, profile_date="29 Dec")
    assert "29 Dec" in reply["text"] and "AI Engineer" in reply["text"]
    assert "don't have a resume" in (await run(Scripted("saved_data")))["text"]


async def test_an_earlier_profile_is_mentioned_once_per_chat():
    state = {"profile": {"headline": "AI Engineer", "skills": ["Python"]}, "profile_date": "29 Dec"}
    first = (await run(Scripted("profile_chat", ShortReply(reply="Python.")), **state))["text"]
    assert "resume you sent on 29 Dec" in first and first.endswith("Python.")
    for earlier in ({"role": "assistant", "text": first}, {"role": "user", "text": "", "sent_resume": True}):
        assert (await run(Scripted("profile_chat", ShortReply(reply="Python.")), history=[earlier], **state))["text"] == "Python."


async def test_questions_about_shown_jobs_carry_our_ranking():
    llm = Scripted("profile_chat", ShortReply(reply="Heizen."))
    await run(llm, profile={"skills": ["Python"]}, last_jobs=[{"rank": 1, "match_percent": 73, "title": "FDE", "company": "Heizen"}])
    assert '"rank": 1, "match_percent": 73' in llm.prompts[-1]
