"""Workflow templates: tasks and their dependencies, defined in code (docs/ARCHITECTURE.md)."""
from dataclasses import dataclass, field

from agents.registry import ARCHITECTURE_DESIGN, DATABASE_DESIGN
from workflows.models import AgentTask, WorkflowRun

AGENT = AgentTask.Kind.AGENT
GATE = AgentTask.Kind.APPROVAL_GATE


@dataclass(frozen=True)
class TaskSpec:
    key: str
    kind: str
    agent: str = ""
    depends_on: list[str] = field(default_factory=list)
    max_attempts: int = 2


TEMPLATES: dict[str, list[TaskSpec]] = {
    WorkflowRun.Template.DESIGN: [
        TaskSpec("architecture", AGENT, ARCHITECTURE_DESIGN),
        TaskSpec("architecture_approval", GATE, depends_on=["architecture"]),
        TaskSpec("database", AGENT, DATABASE_DESIGN, depends_on=["architecture_approval"]),
        TaskSpec("database_approval", GATE, depends_on=["database"]),
    ],
}
