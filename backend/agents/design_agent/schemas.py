"""Pieces shared by the design agents' output schemas (docs/DESIGN_AGENTS.md)."""
from pydantic import BaseModel, ConfigDict, Field, field_validator

CODE_LIST = Field(default_factory=list, max_length=200, description="Requirement codes this serves, such as FR-001.")
ID_FIELD = Field(default="", max_length=20, description="Leave empty: the application assigns ids.")


def strip_nonblank(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    return value


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Uncovered(Strict):
    code: str = Field(min_length=1, max_length=20)
    reason: str = Field(min_length=1, max_length=2000)


class OpenQuestion(Strict):
    id: str = Field(min_length=1, max_length=50)
    question: str = Field(min_length=1, max_length=2000)
    why_it_matters: str = Field(default="", max_length=2000)


class Named(Strict):
    """A section item with a name: names are stripped and must not be blank."""

    @field_validator("name", check_fields=False)
    @classmethod
    def _name(cls, value: str) -> str:
        return strip_nonblank(value)
