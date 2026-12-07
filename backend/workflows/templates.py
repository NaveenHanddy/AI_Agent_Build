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


DESIGN_TASKS = [
    TaskSpec("architecture", AGENT, ARCHITECTURE_DESIGN),
    TaskSpec("architecture_approval", GATE, depends_on=["architecture"]),
    TaskSpec("database", AGENT, DATABASE_DESIGN, depends_on=["architecture_approval"]),
    TaskSpec("database_approval", GATE, depends_on=["database"]),
]

TEMPLATES: dict[str, list[TaskSpec]] = {
    WorkflowRun.Template.DESIGN: DESIGN_TASKS,
    # Change request (task 22): the same steps, but each agent updates the approved design of its
    # kind, changing only its stale sections (designs.stale). The input carries `update: true`.
    WorkflowRun.Template.DESIGN_UPDATE: DESIGN_TASKS,
}
