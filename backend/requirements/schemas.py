"""Pydantic schemas for version data. Everything saved as a version is validated here first
(CLAUDE.md: agent output is validated against a Pydantic schema before it is saved)."""
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _strip_nonblank(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    return value


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Module(_Strict):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)

    _name = field_validator("name")(_strip_nonblank)


class ClarificationQuestion(_Strict):
    id: str = Field(min_length=1, max_length=50)
    question: str = Field(min_length=1, max_length=2000)
    why_it_matters: str = Field(default="", max_length=2000)


class VersionContent(_Strict):
    overview: str = Field(default="", max_length=20000)
    modules: list[Module] = Field(default_factory=list, max_length=200)
    dependencies: list[str] = Field(default_factory=list, max_length=500)
    assumptions: list[str] = Field(default_factory=list, max_length=500)
    clarification_questions: list[ClarificationQuestion] = Field(default_factory=list, max_length=200)


class ItemData(_Strict):
    """One requirement. `code` is set only for an item carried over from an earlier version;
    the application assigns codes to new items."""

    code: Optional[str] = Field(default=None, max_length=20)
    type: Literal["functional", "non_functional", "business_rule", "technical"]
    module: str = Field(default="", max_length=200)
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(min_length=1, max_length=10000)
    priority: Literal["must", "should", "could"]
    source: Literal["stated", "inferred"]
    status: Literal["active", "removed"] = "active"
    acceptance_criteria: list[str] = Field(default_factory=list, max_length=50)
    # Measurable target (AR-10): only for non_functional items; metric and target come together.
    metric: str = Field(default="", max_length=200)
    target: str = Field(default="", max_length=100)
    unit: str = Field(default="", max_length=50)

    _title = field_validator("title", "description")(_strip_nonblank)

    @field_validator("metric", "target", "unit")
    @classmethod
    def _strip(cls, value: str) -> str:
        return " ".join(value.split())

    @property
    def has_target(self) -> bool:
        return bool(self.metric and self.target)

    @field_validator("acceptance_criteria")
    @classmethod
    def _criteria(cls, value: list[str]) -> list[str]:
        cleaned = [c.strip() for c in value]
        if any(not c for c in cleaned):
            raise ValueError("acceptance criteria must not be blank")
        if any(len(c) > 2000 for c in cleaned):
            raise ValueError("an acceptance criterion is longer than 2000 characters")
        return cleaned

    @model_validator(mode="after")
    def _functional_needs_criteria(self):
        if self.type == "functional" and self.status == "active" and not self.acceptance_criteria:
            raise ValueError("an active functional requirement needs at least one acceptance criterion")
        return self

    @model_validator(mode="after")
    def _target_fields(self):
        if self.type != "non_functional":
            # Only non-functional requirements have targets; values left from a type change are dropped.
            self.metric = self.target = self.unit = ""
        elif bool(self.metric) != bool(self.target):
            raise ValueError("a measurable target needs both a metric and a target value")
        return self


class VersionData(_Strict):
    content: VersionContent
    items: list[ItemData] = Field(max_length=1000)
