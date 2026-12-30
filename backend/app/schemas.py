"""The exact shape each model call must return."""
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class QuestionType(StrEnum):
    PROGRAMS = "Programs and fees"
    SCHEDULE = "Dates and schedule"
    ABOUT = "About Alumnx"
    CAREER = "Career advice"
    TALENT_HUNT = "Talent Hunt"
    JOBS = "Jobs and resume"
    OTHER = "Other"


class RouteChoice(BaseModel):
    route: Literal["alumnx", "job_search", "resume_help", "profile_chat", "saved_data", "small_talk", "unclear"]
    question_type: QuestionType
    standalone_question: str = Field(description="The latest message rewritten so it makes sense without the chat history")
    clarifying_question: str = Field(default="", description="Only for the unclear route: one short question to ask")


class Evidence(BaseModel):
    section_id: str = Field(description="For example S12")
    quote: str = Field(description="Copied exactly, character for character, from that section")


class KBAnswer(BaseModel):
    evidence: list[Evidence] = Field(description="Every quote needed to support the answer. Empty if nothing is found.")
    found: bool = Field(description="True if the Knowledge Base answers the question at least partly")
    answer: str = Field(description="The reply to the user. Empty if found is false.")
    missing_topic: str = Field(default="", description="2 to 5 words naming what the Knowledge Base does not cover, or empty")


class ShortReply(BaseModel):
    reply: str


class SkillsProfile(BaseModel):
    headline: str = Field(description="One line, for example: Backend engineer with 3 years in fintech")
    years_experience: float | None = Field(description="Total paid work experience in years; 0 for students; null if unclear")
    roles: list[str] = Field(description="1 to 3 job titles that suit this person now")
    skills: list[str] = Field(description="Up to 25 concrete skills named in the resume, strongest first")
    qualifications: list[str] = Field(description="Degrees and certifications, up to 5")
    locations: list[str] = Field(description="Current city and country if stated, else empty")


class SearchPlan(BaseModel):
    queries: list[str] = Field(description="3 to 5 short searches of 1 to 3 words each")
    roles: list[str] = Field(description="Job titles being sought")
    skills: list[str] = Field(description="Skills the person has or asked for")
    years_experience: float | None
    locations: list[str] = Field(description="Places wanted, or Remote; empty if not stated")


class JobReason(BaseModel):
    number: int
    fit: str = Field(description="One sentence on why it suits this person")
    advice: str = Field(description="One short sentence on closing the main gap, or empty")


class JobReasons(BaseModel):
    intro: str = Field(description="One or two sentences introducing the list")
    jobs: list[JobReason]


class Summary(BaseModel):
    summary: str


class SentimentResult(BaseModel):
    sentiment: Literal["happy", "neutral", "not_happy"]
    reason: str = Field(description="One short sentence, no personal details")
