from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

from .tools import source_url

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
Depth = Literal["quick", "standard", "deep"]
LIMITS = {"quick": (4, 4, 1), "standard": (6, 6, 2), "deep": (8, 6, 2)}


class ResearchInput(BaseModel):
    topic: Short
    scope: str = Field("", max_length=1200)
    depth: Depth = "quick"
    urls: list[str] = Field(default_factory=list, max_length=12)
    web_search: bool = True
    fixture: bool = False
    model: Literal["default", "alternative"] | None = None


    @field_validator("urls")
    @classmethod
    def validate_urls(cls, values):
        return list(dict.fromkeys(source_url(value) for value in values))


class Plan(BaseModel):
    scope: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]
    questions: list[Short] = Field(min_length=1, max_length=5)
    queries: list[Short] = Field(min_length=1, max_length=5)


class Claim(BaseModel):
    statement: Short
    source_id: Short
    quote: Annotated[str, StringConstraints(strip_whitespace=True, min_length=24, max_length=420)]


class Calculation(BaseModel):
    operation: Literal["difference", "percent_change"]
    left_claim: int = Field(ge=1, le=7)
    right_claim: int = Field(ge=1, le=7)
    left: Annotated[str, StringConstraints(pattern=r"^-?[0-9]{1,12}(\.[0-9]{1,6})?$")]
    right: Annotated[str, StringConstraints(pattern=r"^-?[0-9]{1,12}(\.[0-9]{1,6})?$")]
    unit: Annotated[str, StringConstraints(pattern=r"^[A-Za-z%°][A-Za-z0-9%°/ ]{0,11}$")]


class Analysis(BaseModel):
    claims: list[Claim] = Field(max_length=7)
    gaps: list[Short] = Field(default_factory=list, max_length=5)
    comparisons: list[Short] = Field(default_factory=list, max_length=5)
    calculations: list[Calculation] = Field(default_factory=list, max_length=2)


class EvidenceSelection(BaseModel):
    evidence: int = Field(ge=1, le=24)
    statement: Short


class CompactAnalysis(BaseModel):
    claims: list[EvidenceSelection] = Field(max_length=5)
    gaps: list[Short] = Field(default_factory=list, max_length=3)
    comparisons: list[Short] = Field(default_factory=list, max_length=3)
    calculations: list[Calculation] = Field(default_factory=list, max_length=2)


class Verdict(BaseModel):
    claim: int = Field(ge=1, le=7)
    result: Literal["supported", "unsupported", "contradicted"]
    reason: Short


class Verification(BaseModel):
    verdicts: list[Verdict] = Field(max_length=7)
    follow_up: list[Short] = Field(default_factory=list, max_length=3)


class Narrative(BaseModel):
    summary_claims: list[int] = Field(max_length=5)
    conclusions: list[Short] = Field(max_length=5)
    limitations: list[Short] = Field(max_length=5)


class Preferences(BaseModel):
    appearance: Literal["system", "light", "dark"] = "system"
    reduced_motion: bool = False
    depth: Depth = "quick"
    model: Literal["default", "alternative"] = "default"
    temperature: float = Field(0.15, ge=0, le=0.7)
    context: int = Field(4096, ge=2048, le=4096)
    output_tokens: int = Field(700, ge=350, le=1000)
    web_search: bool = True

