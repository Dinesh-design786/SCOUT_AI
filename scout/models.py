from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl, field_validator


class Request(BaseModel):
    role: str = Field(default="", max_length=90)
    location: str = Field(default="", max_length=90)
    country: Literal["us", "in", "gb", "ca", "au", "de"] = "us"
    level: Literal["", "Junior", "Senior", "Staff", "Lead"] = ""
    mode: Literal["", "Remote", "OnSite", "Hybrid"] = ""
    currency: Literal["", "USD", "INR", "GBP", "CAD", "AUD", "EUR"] = ""
    review: bool = False


class Plan(BaseModel):
    titles: list[str] = Field(min_length=1, max_length=5)
    location: str
    days: int = Field(ge=1, le=365)
    target: int = Field(ge=1, le=300)


class Job(BaseModel):
    id: str
    title: str
    company: str
    location: str
    posted: date
    link: str

    @field_validator("link")
    @classmethod
    def validate_link(cls, value: str) -> str:
        return str(HttpUrl(value))

    source: str
    text: str = ""
    annual: float | None = None
    pay_note: str = ""
    skills: list[str] = Field(default_factory=list)


class Extraction(BaseModel):
    skills: list[str]


class Insight(BaseModel):
    finding: str
    confidence: Literal["High", "Medium", "Low"]
    count: int
    evidence: list[str]


class Advice(BaseModel):
    title: str
    salary_band: str
    skills: list[str]


class Outlook(BaseModel):
    rating: Literal["Favourable", "Competitive", "Hard to fill"]
    reason: str


class Brief(BaseModel):
    request: Request
    summary: str
    insights: list[Insight]
    recommendations: Advice
    outlook: Outlook
    run_notes: list[str]
    evidence: list[Job]
