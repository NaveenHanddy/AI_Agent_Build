"""Evaluation cases for the design agents (task 25, AR-01): the case model, the agent input built
in memory, how a case runs, and the check types both design agents share.

A case holds made-up approved requirements, project context and (for the database agent) a fixed
approved architecture, so a database score never depends on the architecture agent. Nothing is
read from or saved to a project: the input has the same shape as context.build_for, and the
agent's own render function, masking, prompt version, schema and code checks are used.
"""
from types import SimpleNamespace
from typing import Any, Literal, Optional

from django.conf import settings
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from agents.evals.checks import asks_in, matches, not_in_output
from agents.evals.registry import EvalAgent, register_agent, register_check

ItemType = Literal["functional", "non_functional", "business_rule", "technical"]
TO_COVER = ("functional", "non_functional")


# --- Check specs ----------------------------------------------------------------------------


class Spec(BaseModel):
    """Base of a design check. `type` is checked against the agent's registered types."""

    model_config = ConfigDict(extra="forbid")

    type: str
    name: Optional[str] = None

    def detail(self) -> str:
        return ""

    @property
    def label(self) -> str:
        if self.name:
            return self.name
        detail = self.detail()
        return f"{self.type} ({detail})" if detail else self.type


class KeywordSpec(Spec):
    keywords: list[str] = Field(min_length=1)

    def detail(self):
        return ", ".join(self.keywords[:2])


class ValuesSpec(Spec):
    values: list[str] = Field(min_length=1)


class TracedSpec(Spec):
    """`code` serves something in `sections` (all sections when empty) or, with allow_uncovered,
    is listed in uncovered_requirements with a reason. Sections are checked per agent."""

    code: str = Field(pattern=r"^(FR|NFR|BR|TR)-\d{3,}$")
    sections: list[str] = Field(default_factory=list)
    allow_uncovered: bool = True

    def detail(self):
        return self.code


# --- Case model -----------------------------------------------------------------------------


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CaseProject(_Strict):
    name: str = Field(min_length=1)
    description: str = ""


class CaseItem(_Strict):
    code: str = Field(pattern=r"^(FR|NFR|BR|TR)-\d{3,}$")
    type: ItemType
    module: str = ""
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    priority: Literal["must", "should", "could"] = "must"
    source: Literal["stated", "inferred"] = "stated"
    acceptance_criteria: list[str] = Field(default_factory=list)
    metric: str = ""
    target: str = ""
    unit: str = ""


class CaseModule(_Strict):
    name: str = Field(min_length=1)
    description: str = ""


class CaseRequirements(_Strict):
    overview: str = ""
    modules: list[CaseModule] = Field(default_factory=list)
    items: list[CaseItem] = Field(min_length=1)

    @field_validator("items")
    @classmethod
    def _unique_codes(cls, items):
        codes = [i.code for i in items]
        if len(codes) != len(set(codes)):
            raise ValueError("requirement codes must be unique")
        return items


class CaseContext(_Strict):
    kind: Literal["standard", "technology", "architecture_decision"]
    title: str = Field(min_length=1)
    content: str = Field(min_length=1)


class DesignCase(_Strict):
    id: str = Field(pattern=r"^[a-z0-9_]+$")
    description: str
    project: CaseProject
    requirements: CaseRequirements
    context: list[CaseContext] = Field(default_factory=list)
    checks: list[Any] = Field(min_length=1)  # parsed by the registry (agents.evals.cases.load_cases)

    def codes(self) -> tuple[set[str], set[str]]:
        """(active codes, codes that must be covered), as designs.services.requirement_codes."""
        items = self.requirements.items
        return {i.code for i in items}, {i.code for i in items if i.type in TO_COVER}


class DatabaseCase(DesignCase):
    architecture: dict

    @model_validator(mode="after")
    def _approved_architecture(self):
        """The fixed architecture must pass the same checks an approved one passed."""
        from designs.services import check_content

        active, to_cover = self.codes()
        data, errors = check_content("architecture", self.architecture, active, to_cover)
        if errors:
            raise ValueError("the architecture is not valid: " + "; ".join(errors[:5]))
        self.architecture = data
        return self


def to_input(case: DesignCase) -> dict:
    """The agent input, shaped as context.build_for returns it, built without the database."""
    from context.services import architecture_input

    data = {
        "project": {"id": None, **case.project.model_dump()},
        "requirements": {
            "id": None, "number": 1, "overview": case.requirements.overview,
            "modules": [m.model_dump() for m in case.requirements.modules],
            "items": [i.model_dump() for i in case.requirements.items],
        },
        "context": [{"id": n, **entry.model_dump()} for n, entry in enumerate(case.context, start=1)],
        "sources": {},
    }
    if isinstance(case, DatabaseCase):
        data["architecture"] = architecture_input(SimpleNamespace(id=None, number=1, content=case.architecture))
    return data


def masked_text(spec, case: DesignCase) -> str:
    """What the model is sent as the user message: the agent's render, then masking."""
    from agents.requirement_agent.masking import mask

    return mask(spec.render(to_input(case))).text


def producer(spec):
    """How a case of the design agent `spec` (a DesignAgentSpec) runs: the agent's own prompt,
    schema and code checks, with one retry carrying the problems, as in real runs."""

    def produce(case: DesignCase, eval_run, config=None) -> tuple[Optional[dict], str, int]:
        from agents.design_agent.prompts import build_messages
        from agents.design_agent.runner import MAX_ATTEMPTS
        from agents.evals.runner import tokens
        from ai_models import service
        from ai_models.errors import ModelError, ModelOutputError
        from designs.services import check_content

        text = masked_text(spec, case)
        active, to_cover = case.codes()
        architecture = case.architecture if isinstance(case, DatabaseCase) else None
        start = tokens(eval_run)
        errors: list[str] = []
        for attempt in range(1, MAX_ATTEMPTS + 1):
            if tokens(eval_run) - start >= settings.AGENT_MAX_TOKENS_PER_RUN:
                return None, "token limit reached", attempt - 1
            try:
                result = service.generate(
                    purpose=spec.purpose,
                    messages=build_messages(spec.system_prompt, text, errors or None),
                    schema=spec.schema,
                    eval_run=eval_run,
                    config=config,
                )
            except ModelOutputError as exc:
                errors = exc.errors
                continue
            except ModelError as exc:
                return None, f"model error: {exc.code}", attempt
            data, errors = check_content(spec.kind, result.output.model_dump(), active, to_cover, architecture)
            if errors:
                continue
            return data, "", attempt
        return None, f"invalid output {MAX_ATTEMPTS} times: {'; '.join(errors[:3])}", MAX_ATTEMPTS

    return produce


def active_config(purpose: str):
    """As real design runs: the purpose's model, else the requirement analysis model."""
    from agents.design_agent.runner import model_config

    return model_config(purpose)


# --- Shared checks --------------------------------------------------------------------------


def traced_check(sections: dict[str, str]):
    """A `traced` check for an agent whose traced sections are `sections` (name in the case ->
    key in the output)."""

    def traced(check: TracedSpec, output: dict) -> tuple[bool, str]:
        names = check.sections or list(sections)
        unknown = [s for s in names if s not in sections]
        if unknown:
            return False, f"unknown section {', '.join(unknown)}"
        found = [
            item.get("name") or item.get("item") or "?"
            for section in names for item in output.get(sections[section], [])
            if check.code in item.get("requirement_codes", [])
        ]
        if found:
            return True, f"traced by {', '.join(found[:3])}"
        uncovered = [u for u in output.get("uncovered_requirements", []) if u.get("code") == check.code]
        if uncovered and check.allow_uncovered:
            reason = uncovered[0].get("reason", "").strip()
            return bool(reason), "listed as uncovered with a reason" if reason else "listed as uncovered without a reason"
        where = f" in {', '.join(names)}" if check.sections else ""
        if uncovered:
            return False, f"listed as uncovered, not traced{where}"
        return False, f"not traced{where}"

    return traced


def asks_question(check: KeywordSpec, output: dict) -> tuple[bool, str]:
    return asks_in(output.get("open_questions", []), [], check.keywords)


def keyword_check(section: str, fields: tuple[str, ...], what: str, kind_field: Optional[str] = None):
    """has_<x> / no_<x>: an entry of `section` whose `fields` match the keywords."""

    def check_fn(check, output):
        kind = getattr(check, "kind", None)
        found = [
            entry.get(fields[0], "?") for entry in output.get(section, [])
            if (kind is None or entry.get(kind_field) == kind)
            and matches(" ".join(str(entry.get(f, "")) for f in fields).lower(), check.keywords)
        ]
        if check.type.startswith("has_"):
            return bool(found), f"matched: {', '.join(found[:3])}" if found else f"no matching {what}"
        return not found, f"unexpected: {', '.join(found[:3])}" if found else "none, as expected"

    return check_fn


def register_design_agent(spec, case_model: type[DesignCase], sections: dict[str, str]):
    """Register a design agent's evaluation set with the shared check types."""
    traced_spec = type(f"{spec.agent.title().replace('_', '')}TracedSpec", (TracedSpec,), {
        "__annotations__": {"sections": list[Literal[tuple(sections)]]},
        "sections": Field(default_factory=list),
    })
    register_check(spec.agent, "traced", spec=traced_spec)(traced_check(sections))
    register_check(spec.agent, "asks_question", spec=KeywordSpec)(asks_question)
    register_check(spec.agent, "not_in_output", spec=ValuesSpec)(not_in_output)
    return register_agent(EvalAgent(
        name=spec.agent, case_model=case_model, prompt_version=lambda: spec.prompt_version, purpose=spec.purpose,
        produce=producer(spec), active_config=active_config,
    ))
