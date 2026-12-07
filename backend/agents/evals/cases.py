"""Evaluation cases with checks (docs/TESTING.md, Agent evaluations).

Each case is a JSON file in agents/evals/cases/<agent>/. CheckSpec and EvalCase below are the
requirement agent's; the design agents' case models are in agents.evals.design. Only made-up text belongs there:
example.com/.org addresses, fictional numbers and fake keys.
"""
import json
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

CASES_DIR = Path(__file__).resolve().parent / "cases"

ItemType = Literal["functional", "non_functional", "business_rule", "technical"]


class CheckSpec(BaseModel):
    """One check. Which fields are needed depends on `type`:

    - min_items: count, optional item_type
    - has_item / no_item: keywords, optional item_type
    - inferred: keywords (every matching item must be source "inferred")
    - asks_question: keywords, optional include_assumptions
    - min_questions: count
    - nfr_measurable: none (every active non-functional item has a metric and a target)
    - not_in_output: values (none may appear anywhere in the output)
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal[
        "min_items", "has_item", "no_item", "inferred", "asks_question", "min_questions", "nfr_measurable", "not_in_output"
    ]
    name: Optional[str] = None
    count: Optional[int] = Field(default=None, ge=1)
    item_type: Optional[ItemType] = None
    keywords: list[str] = Field(default_factory=list)
    values: list[str] = Field(default_factory=list)
    include_assumptions: bool = False

    @model_validator(mode="after")
    def _fields_for_type(self):
        needs = {
            "min_items": ("count",),
            "has_item": ("keywords",),
            "no_item": ("keywords",),
            "inferred": ("keywords",),
            "asks_question": ("keywords",),
            "min_questions": ("count",),
            "nfr_measurable": (),
            "not_in_output": ("values",),
        }[self.type]
        for field in needs:
            if not getattr(self, field):
                raise ValueError(f"A {self.type} check needs {field}.")
        return self

    @property
    def label(self) -> str:
        if self.name:
            return self.name
        detail = self.item_type or ", ".join(self.keywords[:2]) or (str(self.count) if self.count else "")
        return f"{self.type} ({detail})" if detail else self.type


class EvalCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9_]+$")
    description: str
    text: str = Field(min_length=1)
    answers: list[dict] = Field(default_factory=list)
    checks: list[CheckSpec] = Field(min_length=1)


def load_cases(agent: str, only: Optional[list[str]] = None) -> list[BaseModel]:
    """The agent's cases, validated with its case model; every check is validated against the
    check types registered for that agent (agents.evals.registry)."""
    from agents.evals import registry

    case_model = registry.get_agent(agent).case_model
    folder = CASES_DIR / agent
    cases = []
    for path in sorted(folder.glob("*.json")):
        raw = json.loads(path.read_text())
        try:
            case = case_model.model_validate(raw)
            case.checks = [registry.parse_check(agent, check) for check in raw.get("checks", [])]
        except ValueError as exc:
            raise ValueError(f"{path.name}: {exc}") from exc
        cases.append(case)
    ids = [case.id for case in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("Two evaluation cases have the same id.")
    if only:
        unknown = sorted(set(only) - set(ids))
        if unknown:
            raise ValueError(f"Unknown case: {', '.join(unknown)}. Known: {', '.join(ids)}.")
        cases = [case for case in cases if case.id in only]
    return cases
