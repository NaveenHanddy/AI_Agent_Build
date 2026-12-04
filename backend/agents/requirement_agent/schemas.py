"""What the model must return (docs/REQUIREMENT_AGENT.md, output schema)."""
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class _Lenient(BaseModel):
    # Unknown extra keys from the model are ignored; everything saved is re-validated
    # against requirements.schemas.VersionData before it is stored.
    model_config = ConfigDict(extra="ignore")


class AnalysisModule(_Lenient):
    name: str
    description: str = ""


class AnalysisRequirement(_Lenient):
    code: Optional[str] = Field(default=None, description="Ignored: the application assigns codes.")
    type: Literal["functional", "non_functional", "business_rule", "technical"]
    module: str = ""
    title: str
    description: str
    priority: Literal["must", "should", "could"]
    source: Literal["stated", "inferred"]
    acceptance_criteria: list[str] = Field(default_factory=list)
    metric: str = Field(default="", description="Non-functional only: what is measured, e.g. 'p95 page load time'.")
    target: str = Field(default="", description="Non-functional only: the value to meet, e.g. '2' or '99.9'.")
    unit: str = Field(default="", description="Non-functional only: the unit, e.g. 'seconds' or '%'.")


class AnalysisQuestion(_Lenient):
    id: str
    question: str
    why_it_matters: str = ""


class AnalysisOutput(_Lenient):
    overview: str
    modules: list[AnalysisModule] = Field(default_factory=list)
    requirements: list[AnalysisRequirement] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    clarification_questions: list[AnalysisQuestion] = Field(default_factory=list)

    def to_version_data(self) -> dict:
        """Shape for requirements.services.create_version. Model-proposed codes are dropped."""
        return {
            "content": {
                "overview": self.overview,
                "modules": [m.model_dump() for m in self.modules],
                "dependencies": self.dependencies,
                "assumptions": self.assumptions,
                "clarification_questions": [q.model_dump() for q in self.clarification_questions],
            },
            "items": [r.model_dump(exclude={"code"}) for r in self.requirements],
        }


def missing_target_errors(output: "AnalysisOutput") -> list[str]:
    """Prompt v2 rule: every non-functional requirement has a metric and a target."""
    return [
        f"requirements.{n}: non-functional requirement '{r.title}' needs a metric and a target"
        for n, r in enumerate(output.requirements)
        if r.type == "non_functional" and not (r.metric.strip() and r.target.strip())
    ]
