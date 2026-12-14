"""Checkpoint data stays JSON-serialisable so paused runs survive a restart."""
from typing import Literal, NotRequired, TypedDict

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Scope(Contract):
    role: str
    location: str
    country: str = Field(description="Two-letter country code, or empty if unknown")
    seniority: str = ""
    work_mode: Literal["any", "remote", "hybrid", "onsite"] = "any"
    currency: str = ""
    days: int | None = Field(default=None, ge=1, le=365)
    questions: list[str] = Field(default_factory=list, max_length=3)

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
    search_plan: SearchPlan
    rounds: list[SearchRound]
    postings: dict[str, Posting]
    facts: dict[str, list[str]]
    warnings: list[str]
    metrics: dict
    status: str
    brief: dict
