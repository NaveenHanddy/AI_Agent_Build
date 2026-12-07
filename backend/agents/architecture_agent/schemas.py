"""Output schema of the Architecture Design Agent (docs/DESIGN_AGENTS.md, `ArchitectureOutput`).
Agent output and edits are both validated with it, then by designs.checks."""
from typing import Literal

from pydantic import Field

from agents.design_agent.schemas import CODE_LIST, ID_FIELD, Named, OpenQuestion, Strict, Uncovered


class Technology(Strict):
    layer: Literal["frontend", "backend", "database", "infrastructure", "integration", "other"]
    choice: str = Field(min_length=1, max_length=200)
    reason: str = Field(min_length=1, max_length=2000)
    alternatives: list[str] = Field(default_factory=list, max_length=10)
    source: Literal["stated", "inferred", "context"]


class Component(Named):
    id: str = ID_FIELD
    name: str = Field(min_length=1, max_length=200)
    type: Literal["frontend", "backend", "worker", "database", "external", "other"]
    responsibility: str = Field(min_length=1, max_length=3000)
    interfaces: list[str] = Field(default_factory=list, max_length=30)
    requirement_codes: list[str] = CODE_LIST


class Integration(Named):
    id: str = ID_FIELD
    name: str = Field(min_length=1, max_length=200)
    purpose: str = Field(min_length=1, max_length=2000)
    direction: Literal["inbound", "outbound", "both"]
    requirement_codes: list[str] = CODE_LIST


class Infrastructure(Strict):
    id: str = ID_FIELD
    item: str = Field(min_length=1, max_length=200)
    requirement: str = Field(min_length=1, max_length=2000, description="What it must provide.")
    requirement_codes: list[str] = CODE_LIST


class LowLevel(Strict):
    component: str = Field(min_length=1, max_length=200, description="The name of a component.")
    details: str = Field(min_length=1, max_length=10000)


class Diagram(Strict):
    kind: Literal["component", "data_flow"]
    title: str = Field(min_length=1, max_length=200)
    mermaid: str = Field(min_length=1, max_length=20000, description="Mermaid flowchart text.")


class Decision(Strict):
    id: str = ID_FIELD
    title: str = Field(min_length=1, max_length=200)
    decision: str = Field(min_length=1, max_length=3000)
    reason: str = Field(min_length=1, max_length=3000)
    alternatives: list[str] = Field(default_factory=list, max_length=10)


class ArchitectureOutput(Strict):
    overview: str = Field(default="", max_length=5000)
    technology_stack: list[Technology] = Field(default_factory=list, max_length=50)
    components: list[Component] = Field(min_length=1, max_length=100)
    integrations: list[Integration] = Field(default_factory=list, max_length=100)
    infrastructure: list[Infrastructure] = Field(default_factory=list, max_length=100)
    high_level: str = Field(default="", max_length=20000)
    low_level: list[LowLevel] = Field(default_factory=list, max_length=100)
    diagrams: list[Diagram] = Field(min_length=2, max_length=10)
    decisions: list[Decision] = Field(default_factory=list, max_length=50)
    uncovered_requirements: list[Uncovered] = Field(default_factory=list, max_length=500)
    open_questions: list[OpenQuestion] = Field(default_factory=list, max_length=50)
