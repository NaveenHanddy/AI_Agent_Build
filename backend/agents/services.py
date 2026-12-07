"""Starting, cancelling and resuming analysis runs. Callers check project access first."""
from datetime import timedelta
from typing import Optional

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from agents.models import AgentExecution
from agents.registry import REQUIREMENT_ANALYSIS
from audit.services import record_for_project_id
from projects.models import Project
from requirements.models import ProjectRequirement

Status = AgentExecution.Status
ACTIVE = (Status.PENDING, Status.RUNNING)
RESUMABLE = (Status.FAILED, Status.INTERRUPTED, Status.CANCELLED)
INTERRUPTED_MESSAGE = "The worker stopped before the run finished. Resume it to continue."


class AnalysisError(Exception):
    def __init__(self, message: str, status: int) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def stale_after() -> timedelta:
    """A run still marked running this long after its last update has lost its worker:
    Celery kills a run 30 s after its time limit."""
    return timedelta(seconds=settings.AGENT_RUN_TIME_LIMIT_SECONDS + 30 + 60)


def _enqueue(execution_id: int) -> None:
    from agents.tasks import run_analysis

    transaction.on_commit(lambda: run_analysis.delay(execution_id))


def _check_no_running_workflow(project: Project) -> None:
    from workflows.services import RUNNING, active_workflow

    if active_workflow(project.id, RUNNING):
        raise AnalysisError("A design workflow is running in this project. Wait for it to finish.", 409)


def _in_workflow(execution: AgentExecution) -> bool:
    return execution.workflow_tasks.exists()


def _check_no_active_run(project: Project, exclude_id: Optional[int] = None) -> None:
    active = AgentExecution.objects.filter(project=project, status__in=ACTIVE)
    if exclude_id is not None:
        active = active.exclude(pk=exclude_id)
    for run in active:
        mark_if_interrupted(run)
        if run.status in ACTIVE:
            raise AnalysisError("This project already has an analysis in progress.", 409)


def start_analysis(
    project: Project, user, source_input_id: Optional[int], answers: list[dict], fresh: bool = False
) -> AgentExecution:
    with transaction.atomic():
        project = Project.objects.select_for_update().get(pk=project.pk)
        if project.status == Project.Status.ARCHIVED:
            raise AnalysisError("Archived projects cannot be analysed.", 409)
        inputs = ProjectRequirement.objects.filter(project=project)
        source = inputs.filter(pk=source_input_id).first() if source_input_id else inputs.first()
        if source is None:
            message = "Requirement input not found." if source_input_id else "Submit requirement text first."
            raise AnalysisError(message, 404 if source_input_id else 422)
        _check_no_active_run(project)
        _check_no_running_workflow(project)
        execution = AgentExecution.objects.create(
            project=project,
            agent=REQUIREMENT_ANALYSIS,
            created_by=user,
            input={"source_input_id": source.id, "answers": answers, "fresh": fresh},
        )
        record_for_project_id(
            "analysis.started", project.id, user=user,
            run_id=execution.id, requirement_id=source.id, answers=len(answers),
        )
        _enqueue(execution.id)
    return execution


def cancel_analysis(execution: AgentExecution, user=None) -> AgentExecution:
    with transaction.atomic():
        locked = AgentExecution.objects.select_for_update().get(pk=execution.pk)
        mark_if_interrupted(locked)
        if locked.status not in ACTIVE:
            raise AnalysisError(f"A {locked.status} analysis cannot be cancelled.", 409)
        now = timezone.now()
        locked.status = Status.CANCELLED
        locked.finished_at = now
        locked.save(update_fields=["status", "finished_at", "updated_at"])
        record_for_project_id("analysis.cancelled", locked.project_id, user=user, run_id=locked.id, step=locked.step)
        from workflows.services import on_execution_finished

        on_execution_finished(locked)
    return locked


def resume_analysis(execution: AgentExecution, user=None, from_workflow: bool = False) -> AgentExecution:
    """Resume a run. A step of a workflow is resumed only through its workflow."""
    with transaction.atomic():
        Project.objects.select_for_update().get(pk=execution.project_id)
        locked = AgentExecution.objects.select_for_update().get(pk=execution.pk)
        mark_if_interrupted(locked)
        if locked.status not in RESUMABLE:
            raise AnalysisError(f"A {locked.status} analysis cannot be resumed.", 409)
        if locked.project.status == Project.Status.ARCHIVED:
            raise AnalysisError("Archived projects cannot be analysed.", 409)
        if not from_workflow:
            if _in_workflow(locked):
                raise AnalysisError("This run is a step of a workflow. Resume the workflow instead.", 409)
            _check_no_running_workflow(locked.project)
        _check_no_active_run(locked.project, exclude_id=locked.pk)
        record_for_project_id(
            "analysis.resumed", locked.project_id, user=user,
            run_id=locked.id, previous_status=locked.status, step=locked.step,
        )
        locked.status = Status.PENDING
        locked.error = ""
        locked.finished_at = None
        locked.save(update_fields=["status", "error", "finished_at", "updated_at"])
        _enqueue(locked.id)
    return locked


def mark_if_interrupted(execution: AgentExecution) -> AgentExecution:
    """Mark a run whose worker died as interrupted (docs/ARCHITECTURE.md)."""
    if execution.status != Status.RUNNING:
        return execution
    cutoff = timezone.now() - stale_after()
    now = timezone.now()
    with transaction.atomic():
        updated = AgentExecution.objects.filter(
            pk=execution.pk, status=Status.RUNNING, updated_at__lt=cutoff
        ).update(status=Status.INTERRUPTED, error=INTERRUPTED_MESSAGE, finished_at=now, updated_at=now)
        if updated:
            record_for_project_id("analysis.interrupted", execution.project_id, run_id=execution.pk, step=execution.step)
    if updated:
        execution.refresh_from_db()
    return execution
