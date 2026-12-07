"""The Architecture Design Agent's evaluation set (task 25, AR-01). Cases are in
agents/evals/cases/architecture_design/; shared design checks are in agents.evals.design."""
from typing import Literal, Optional

from pydantic import Field

from agents.architecture_agent.agent import SPEC
from agents.evals.checks import matches
from agents.evals.design import DesignCase, KeywordSpec, Spec, keyword_check, register_design_agent
from agents.evals.registry import register_check

AGENT = SPEC.agent


class ComponentSpec(KeywordSpec):
    """has_component / no_component; `kind` limits it to one component type."""

    kind: Optional[Literal["frontend", "backend", "worker", "database", "external", "other"]] = None


class StackSpec(Spec):
    """A technology_stack entry whose choice matches, optionally of a layer and a source."""

    keywords: list[str] = Field(min_length=1)
    layer: Optional[Literal["frontend", "backend", "database", "infrastructure", "integration", "other"]] = None
    source: Optional[Literal["stated", "inferred", "context"]] = None

    def detail(self):
        return ", ".join([*self.keywords[:2], *([self.layer] if self.layer else [])])


register_check(AGENT, "has_component", "no_component", spec=ComponentSpec)(
    keyword_check("components", ("name", "responsibility"), "component", kind_field="type")
)
register_check(AGENT, "has_integration", "no_integration", spec=KeywordSpec)(
    keyword_check("integrations", ("name", "purpose"), "integration")
)


@register_check(AGENT, "stack_choice", spec=StackSpec)
def stack_choice(check: StackSpec, output: dict) -> tuple[bool, str]:
    candidates = [
        t for t in output.get("technology_stack", [])
        if matches(t.get("choice", "").lower(), check.keywords) and (check.layer is None or t.get("layer") == check.layer)
    ]
    if not candidates:
        return False, "no matching choice"
    if check.source and not any(t.get("source") == check.source for t in candidates):
        found = ", ".join(f"{t['choice']} ({t.get('source')})" for t in candidates[:3])
        return False, f"source is not {check.source}: {found}"
    return True, f"matched: {', '.join(t['choice'] for t in candidates[:3])}"


register_design_agent(
    SPEC, DesignCase,
    sections={"components": "components", "integrations": "integrations", "infrastructure": "infrastructure"},
)
