"""Workflow templates: tasks and their dependencies, the project modes each allows and its own
start check, defined in code (docs/ARCHITECTURE.md). start_workflow runs the checks every
template shares, then the template's own."""
from dataclasses import dataclass, field
from typing import Callable

from agents.registry import ARCHITECTURE_DESIGN, DATABASE_DESIGN
from projects.models import Project
from workflows.errors import WorkflowError
from workflows.models import AgentTask, WorkflowRun
from workflows.subjects import DESIGN_VERSION

AGENT = AgentTask.Kind.AGENT
GATE = AgentTask.Kind.APPROVAL_GATE
ALL_MODES = tuple(Project.Mode.values)


@dataclass(frozen=True)
class TaskSpec:
    key: str
    kind: str
    agent: str = ""
    depends_on: list[str] = field(default_factory=list)
    max_attempts: int = 2
    subject: str = ""  # gates: the subject type it waits on (workflows.subjects)


@dataclass(frozen=True)
class Template:
    name: str
    tasks: list[TaskSpec]
    # check_start(project, run_input) -> the run's input. Raises WorkflowError. Runs with the
    # project row locked, after the shared checks.
    check_start: Callable[[Project, dict], dict]
    modes: tuple[str, ...] = ALL_MODES


DESIGN_TASKS = [
    TaskSpec("architecture", AGENT, ARCHITECTURE_DESIGN),
    TaskSpec("architecture_approval", GATE, depends_on=["architecture"], subject=DESIGN_VERSION.name),
    TaskSpec("database", AGENT, DATABASE_DESIGN, depends_on=["architecture_approval"]),
    TaskSpec("database_approval", GATE, depends_on=["database"], subject=DESIGN_VERSION.name),
]


def _latest_approved_requirements(project: Project, run_input: dict):
    from context.services import latest_approved_requirements
    from requirements.models import RequirementVersion

    version_id = run_input.get("requirement_version_id")
    if not RequirementVersion.objects.filter(pk=version_id, project=project).exists():
        raise WorkflowError("Requirement version not found.", 404)
    latest = latest_approved_requirements(project.id)
    if latest is None or latest.id != version_id:
        raise WorkflowError("Designs are made from the latest approved requirement version.")
    return latest


def check_design(project: Project, run_input: dict) -> dict:
    """Designs are made from the project's latest approved requirement version."""
    _latest_approved_requirements(project, run_input)
    return run_input


def check_design_update(project: Project, run_input: dict) -> dict:
    """A change request also needs an approved architecture and something out of date."""
    from designs.models import DesignVersion

    latest = _latest_approved_requirements(project, run_input)
    approved = {
        kind: DesignVersion.objects.filter(project=project, kind=kind, status="approved").order_by("-number").first()
        for kind in (DesignVersion.Kind.ARCHITECTURE, DesignVersion.Kind.DATABASE)
    }
    if approved[DesignVersion.Kind.ARCHITECTURE] is None:
        raise WorkflowError("There is no approved architecture to update. Run the design workflow first.")
    if all(d is None or (d.requirement_version_id == latest.id and not d.stale_sections) for d in approved.values()):
        raise WorkflowError("The approved designs are already up to date.")
    return {**run_input, "update": True}


TEMPLATES: dict[str, Template] = {
    WorkflowRun.Template.DESIGN: Template(WorkflowRun.Template.DESIGN, DESIGN_TASKS, check_design),
    # Change request (task 22): the same steps, but each agent updates the approved design of its
    # kind, changing only its stale sections (designs.stale). The input carries `update: true`.
    WorkflowRun.Template.DESIGN_UPDATE: Template(WorkflowRun.Template.DESIGN_UPDATE, DESIGN_TASKS, check_design_update),
}
