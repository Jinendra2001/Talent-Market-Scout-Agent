"""Checkpoint data stays JSON-serialisable so paused runs survive a restart."""
from typing import Annotated, Literal, NotRequired, TypedDict

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


JobTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=90)]


class RoleGroup(Contract):
    title: JobTitle
    aliases: list[JobTitle] = Field(default_factory=list, max_length=6, description="Equivalent job titles for the same work")
    context_terms: list[JobTitle] = Field(default_factory=list, max_length=8, description="When needed, at least one of these domain terms must appear in the ad")


class Scope(Contract):
    role: str
    location: str
    country: str = Field(description="Two-letter country code, or empty if unknown")
    seniority: str = ""
    work_mode: Literal["any", "remote", "hybrid", "onsite"] = "any"
    currency: str = ""
    days: int | None = Field(default=None, ge=1, le=365)
    questions: list[str] = Field(default_factory=list, max_length=3)
    role_options: list[RoleGroup] = Field(default_factory=list, max_length=3, description="One group for a clear occupation with equivalents, or two to three choices for an ambiguous field")

    @field_validator("seniority", "currency", "role", "location", "country")
    @classmethod
    def clean_optional(cls, value):
        value = value.strip()
        return "" if value.casefold() in {"any", "all", "none", "n/a", "unknown", "unspecified", "not specified"} else value


class Exchange(TypedDict):
    questions: list[str]
    answer: str


class Posting(TypedDict):
    id: str
    url: str
    title: str
    employer: str
    location: str
    location_area: NotRequired[list[str]]
    date: str
    text: str
    low: float | None
    high: float | None
    currency: str
    period: str
    predicted: bool


class SearchRound(TypedDict):
    query: str
    days: int
    pages: int
    received: int
    rejected: int
    duplicates: int
    added: int
    issue: str


class PlannedSearch(TypedDict):
    query: str
    days: int
    from_date: str


class SearchPlan(TypedDict):
    scope: dict
    source: str
    target: int
    as_of: str
    attempts: list[PlannedSearch]


class ScoutState(TypedDict, total=False):
    request: str
    source: str
    as_of: str
    target: int
    scope: dict
    exchanges: list[Exchange]
    questions: list[str]
    role_choices: list[dict]
    search_plan: SearchPlan
    rounds: list[SearchRound]
    postings: dict[str, Posting]
    facts: dict[str, list[str]]
    warnings: list[str]
    metrics: dict
    status: str
    brief: dict
