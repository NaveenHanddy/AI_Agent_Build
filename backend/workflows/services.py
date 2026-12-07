"""The orchestrator (FR-016, FR-024, task 19): workflow runs, their tasks, approval gates,
retries, cancel and resume. State lives in PostgreSQL; `advance` is the only thing that moves a
run on, and it runs with the run row locked. Callers check project access first.
"""
import logging
from typing import Optional

from django.db import transaction
from django.utils import timezone

from agents.models import AgentExecution
from audit.services import record_for_project_id
from projects.models import Project
from workflows.models import AgentTask, WorkflowRun
from workflows.templates import TEMPLATES

logger = logging.getLogger(__name__)

RunStatus = WorkflowRun.Status
TaskStatus = AgentTask.Status
ExecStatus = AgentExecution.Status

ACTIVE = (RunStatus.PENDING, RunStatus.RUNNING, RunStatus.WAITING_APPROVAL)
RUNNING = (RunStatus.PENDING, RunStatus.RUNNING)  # An analysis may not run alongside these.
RESUMABLE = (RunStatus.FAILED, RunStatus.CANCELLED)
FINISHED_TASK = (TaskStatus.SUCCEEDED, TaskStatus.FAILED, TaskStatus.CANCELLED)


class WorkflowError(Exception):
    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def enqueue_advance(run_id: int) -> None:
    from workflows.tasks import advance_workflow

    transaction.on_commit(lambda: advance_workflow.delay(run_id))


def _enqueue_execution(execution_id: int) -> None:
    from agents.tasks import run_analysis

    transaction.on_commit(lambda: run_analysis.delay(execution_id))


def active_workflow(project_id: int, statuses=ACTIVE) -> Optional[WorkflowRun]:
    return WorkflowRun.objects.filter(project_id=project_id, status__in=statuses).first()


def _check_no_active_analysis(project: Project) -> None:
    from agents.services import ACTIVE as ACTIVE_EXECUTION, mark_if_interrupted

    for execution in AgentExecution.objects.filter(project=project, status__in=ACTIVE_EXECUTION):
        mark_if_interrupted(execution)
        if execution.status in ACTIVE_EXECUTION:
            raise WorkflowError("An analysis is in progress in this project. Wait for it to finish.")


# --- Start -------------------------------------------------------------------------------------


def start_workflow(project: Project, user, template: str, run_input: dict) -> WorkflowRun:
    """Start a workflow. For `design`, `requirement_version_id` must be the project's latest
    approved requirement version."""
    from context.services import latest_approved_requirements
    from requirements.models import RequirementVersion

    if template not in TEMPLATES:
        raise WorkflowError(f"Unknown workflow template '{template}'.", 422)
    with transaction.atomic():
        project = Project.objects.select_for_update().get(pk=project.pk)
        if project.status == Project.Status.ARCHIVED:
            raise WorkflowError("Archived projects cannot run workflows.")
        version_id = run_input.get("requirement_version_id")
        if not RequirementVersion.objects.filter(pk=version_id, project=project).exists():
            raise WorkflowError("Requirement version not found.", 404)
        latest = latest_approved_requirements(project.id)
        if latest is None or latest.id != version_id:
            raise WorkflowError("Designs are made from the latest approved requirement version.")
        if active_workflow(project.id):
            raise WorkflowError("This project already has a workflow in progress.")
        _check_no_active_analysis(project)
        if template == WorkflowRun.Template.DESIGN_UPDATE:
            _check_update_needed(project, latest)
            run_input = {**run_input, "update": True}

        run = WorkflowRun.objects.create(project=project, template=template, input=run_input, created_by=user)
        for position, spec in enumerate(TEMPLATES[template]):
            AgentTask.objects.create(
                workflow_run=run, key=spec.key, position=position, kind=spec.kind, agent=spec.agent,
                depends_on=list(spec.depends_on), max_attempts=spec.max_attempts,
            )
        record_for_project_id(
            "workflow.started", project.id, user=user, workflow_id=run.id, template=template,
            requirement_version_id=version_id,
        )
        enqueue_advance(run.id)
    return run


def _check_update_needed(project: Project, latest) -> None:
    from designs.models import DesignVersion

    approved = {
        kind: DesignVersion.objects.filter(project=project, kind=kind, status="approved").order_by("-number").first()
        for kind in (DesignVersion.Kind.ARCHITECTURE, DesignVersion.Kind.DATABASE)
    }
    if approved[DesignVersion.Kind.ARCHITECTURE] is None:
        raise WorkflowError("There is no approved architecture to update. Run the design workflow first.")
    if all(d is None or (d.requirement_version_id == latest.id and not d.stale_sections) for d in approved.values()):
        raise WorkflowError("The approved designs are already up to date.")


# --- Advance -----------------------------------------------------------------------------------


def advance(run_id: int) -> Optional[WorkflowRun]:
    """Move a run on: take in finished agent runs, retry temporary failures, start every task
    whose dependencies have succeeded, and set the run's status. Safe to call any time."""
    with transaction.atomic():
        run = WorkflowRun.objects.select_for_update().filter(pk=run_id).first()
        if run is None or run.status not in ACTIVE:
            return run
        now = timezone.now()
        if run.status == RunStatus.PENDING:
            run.status, run.started_at = RunStatus.RUNNING, now
        tasks = list(run.tasks.select_for_update().order_by("position"))
        by_key = {t.key: t for t in tasks}

        for task in tasks:
            if task.kind == AgentTask.Kind.AGENT and task.status == TaskStatus.RUNNING:
                _take_in_execution(run, task, by_key)
                if run.status not in ACTIVE:
                    break

        if run.status in ACTIVE:
            for task in tasks:
                if task.status in (TaskStatus.BLOCKED, TaskStatus.READY) and all(
                    by_key[d].status == TaskStatus.SUCCEEDED for d in task.depends_on
                ):
                    if task.kind == AgentTask.Kind.AGENT:
                        _start_agent(run, task, by_key)
                    elif _already_approved(task, by_key):
                        # A change request kept the approved design as it is: nothing to approve.
                        task.status = TaskStatus.SUCCEEDED
                        task.save(update_fields=["status", "updated_at"])
                        record_for_project_id("workflow.gate_skipped", run.project_id, workflow_id=run.id, task=task.key)
                    else:
                        task.status = TaskStatus.WAITING_APPROVAL
                        task.save(update_fields=["status", "updated_at"])
                        record_for_project_id(
                            "workflow.waiting_approval", run.project_id, workflow_id=run.id, task=task.key
                        )
            _set_run_status(run, tasks)
        run.save()
    return run


def _already_approved(gate: AgentTask, by_key: dict) -> bool:
    from designs.models import DesignVersion

    ids = [by_key[d].output.get("design_version_id") for d in gate.depends_on]
    return bool(ids) and all(ids) and DesignVersion.objects.filter(
        pk__in=ids, status=DesignVersion.Status.APPROVED
    ).count() == len(set(ids))


def _take_in_execution(run: WorkflowRun, task: AgentTask, by_key: dict) -> None:
    from agents.services import mark_if_interrupted

    execution = task.execution
    if execution is None:
        return
    execution.refresh_from_db()
    mark_if_interrupted(execution)
    if execution.status in (ExecStatus.PENDING, ExecStatus.RUNNING):
        return
    state = execution.state or {}
    if execution.status == ExecStatus.SUCCEEDED:
        task.status = TaskStatus.SUCCEEDED
        task.output = {k: state[k] for k in ("design_version_id", "version_id", "reused_from") if state.get(k)}
        task.error = ""
        task.save(update_fields=["status", "output", "error", "updated_at"])
        return
    if execution.status == ExecStatus.CANCELLED:
        task.status = TaskStatus.CANCELLED
        task.save(update_fields=["status", "updated_at"])
        _finish_run(run, RunStatus.CANCELLED, f"The '{task.key}' step was cancelled.")
        record_for_project_id("workflow.cancelled", run.project_id, workflow_id=run.id, task=task.key)
        return
    # Failed or interrupted. Temporary model errors are retried automatically.
    temporary = execution.status == ExecStatus.FAILED and state.get("error_temporary")
    if temporary and task.attempts < task.max_attempts:
        record_for_project_id(
            "workflow.task_retried", run.project_id, workflow_id=run.id, task=task.key, attempt=task.attempts + 1
        )
        _start_agent(run, task, by_key)
        return
    task.status = TaskStatus.FAILED
    task.error = execution.error or "The step failed."
    task.save(update_fields=["status", "error", "updated_at"])
    _finish_run(run, RunStatus.FAILED, f"The '{task.key}' step failed: {task.error}")
    record_for_project_id("workflow.failed", run.project_id, workflow_id=run.id, task=task.key)


def _execution_input(run: WorkflowRun, task: AgentTask, by_key: dict, fresh: bool) -> dict:
    upstream = {k: t.output for k, t in by_key.items() if t.status == TaskStatus.SUCCEEDED and t.output}
    return {**run.input, "workflow_run_id": run.id, "task_key": task.key, "upstream": upstream, "fresh": fresh}


def _start_agent(run: WorkflowRun, task: AgentTask, by_key: dict, fresh: bool = False) -> None:
    execution = AgentExecution.objects.create(
        project_id=run.project_id,
        agent=task.agent,
        created_by=run.created_by,
        input=_execution_input(run, task, by_key, fresh),
    )
    task.execution = execution
    task.attempts += 1
    task.status = TaskStatus.RUNNING
    task.error = ""
    task.save(update_fields=["execution", "attempts", "status", "error", "updated_at"])
    _enqueue_execution(execution.id)


def _set_run_status(run: WorkflowRun, tasks: list[AgentTask]) -> None:
    statuses = {t.status for t in tasks}
    if statuses == {TaskStatus.SUCCEEDED}:
        _finish_run(run, RunStatus.SUCCEEDED, "")
        record_for_project_id("workflow.succeeded", run.project_id, workflow_id=run.id)
    elif TaskStatus.WAITING_APPROVAL in statuses and TaskStatus.RUNNING not in statuses:
        run.status = RunStatus.WAITING_APPROVAL
    else:
        run.status = RunStatus.RUNNING


def _finish_run(run: WorkflowRun, status: str, error: str) -> None:
    run.status = status
    run.error = error
    run.finished_at = timezone.now()


def on_execution_finished(execution: AgentExecution) -> None:
    """Called when an agent run ends or is cancelled: its workflow, if any, moves on."""
    task = AgentTask.objects.filter(execution=execution).select_related("workflow_run").first()
    if task is not None and task.workflow_run.status in ACTIVE:
        enqueue_advance(task.workflow_run_id)


# --- Approval gates ------------------------------------------------------------------------------


def waiting_gate_for(project_id: int, agent_task_key: str, output_key: str, output_id: int) -> Optional[AgentTask]:
    """The gate waiting on the output of `agent_task_key` (for example the architecture step's
    design version) in the project's active workflow."""
    run = active_workflow(project_id)
    if run is None:
        return None
    producer = run.tasks.filter(key=agent_task_key, output__contains={output_key: output_id}).first()
    if producer is None:
        return None
    return run.tasks.filter(
        kind=AgentTask.Kind.APPROVAL_GATE, status=TaskStatus.WAITING_APPROVAL, depends_on__contains=[producer.key]
    ).first()


def decide_gate(gate: AgentTask, approved: bool, user, comment: str = "") -> WorkflowRun:
    """Record the owner's decision on a waiting gate. Approval lets the workflow continue;
    rejection cancels it (resuming it later runs the rejected step again). Called in the same
    transaction as the approval row by the code that approves the gate's subject."""
    with transaction.atomic():
        run = WorkflowRun.objects.select_for_update().get(pk=gate.workflow_run_id)
        gate = AgentTask.objects.select_for_update().get(pk=gate.pk)
        if gate.kind != AgentTask.Kind.APPROVAL_GATE or gate.status != TaskStatus.WAITING_APPROVAL:
            raise WorkflowError("This step is not waiting for approval.")
        if approved:
            gate.status = TaskStatus.SUCCEEDED
            gate.save(update_fields=["status", "updated_at"])
            record_for_project_id("workflow.gate_approved", run.project_id, user=user, workflow_id=run.id, task=gate.key)
            enqueue_advance(run.id)
            return run
        gate.status = TaskStatus.CANCELLED
        gate.error = "Rejected by the owner."
        gate.save(update_fields=["status", "error", "updated_at"])
        for key in gate.depends_on:
            producer = run.tasks.select_for_update().get(key=key)
            producer.status = TaskStatus.CANCELLED
            producer.output = {**producer.output, "rejected": True}
            producer.save(update_fields=["status", "output", "updated_at"])
        _finish_run(run, RunStatus.CANCELLED, f"The owner rejected the result of the '{', '.join(gate.depends_on)}' step.")
        run.save()
        record_for_project_id("workflow.gate_rejected", run.project_id, user=user, workflow_id=run.id, task=gate.key)
    return run


# --- Cancel and resume -----------------------------------------------------------------------------


def cancel_workflow(run: WorkflowRun, user) -> WorkflowRun:
    from agents.services import ACTIVE as ACTIVE_EXECUTION

    with transaction.atomic():
        run = WorkflowRun.objects.select_for_update().get(pk=run.pk)
        if run.status not in ACTIVE:
            raise WorkflowError(f"A {run.status} workflow cannot be cancelled.")
        now = timezone.now()
        for task in run.tasks.select_for_update():
            if task.status in FINISHED_TASK:
                continue
            if task.execution_id:
                AgentExecution.objects.filter(pk=task.execution_id, status__in=ACTIVE_EXECUTION).update(
                    status=ExecStatus.CANCELLED, finished_at=now, updated_at=now
                )
            task.status = TaskStatus.CANCELLED
            task.save(update_fields=["status", "updated_at"])
        _finish_run(run, RunStatus.CANCELLED, "Cancelled.")
        run.save()
        record_for_project_id("workflow.cancelled", run.project_id, user=user, workflow_id=run.id)
    return run


def resume_workflow(run: WorkflowRun, user) -> WorkflowRun:
    """Run failed and cancelled tasks again. Tasks that succeeded are not run again. An agent
    step continues its saved run; a step whose result was rejected runs fresh."""
    from agents.services import RESUMABLE as RESUMABLE_EXECUTION, resume_analysis

    with transaction.atomic():
        project = Project.objects.select_for_update().get(pk=run.project_id)
        run = WorkflowRun.objects.select_for_update().get(pk=run.pk)
        if run.status not in RESUMABLE:
            raise WorkflowError(f"A {run.status} workflow cannot be resumed.")
        if project.status == Project.Status.ARCHIVED:
            raise WorkflowError("Archived projects cannot run workflows.")
        if active_workflow(project.id):
            raise WorkflowError("This project already has a workflow in progress.")
        _check_no_active_analysis(project)
        tasks = list(run.tasks.select_for_update().order_by("position"))
        by_key = {t.key: t for t in tasks}
        for task in tasks:
            if task.status not in (TaskStatus.FAILED, TaskStatus.CANCELLED):
                continue
            task.error = ""
            execution = task.execution
            if task.kind == AgentTask.Kind.APPROVAL_GATE or execution is None:
                task.status = TaskStatus.BLOCKED
                task.save(update_fields=["status", "error", "updated_at"])
            elif task.output.get("rejected") or execution.status not in RESUMABLE_EXECUTION:
                task.output, task.attempts = {}, 0
                _start_agent(run, task, by_key, fresh=True)
            else:
                task.status, task.attempts = TaskStatus.RUNNING, 1
                task.save(update_fields=["status", "attempts", "error", "updated_at"])
                resume_analysis(execution, user, from_workflow=True)
        run.status, run.error, run.finished_at = RunStatus.RUNNING, "", None
        run.save()
        record_for_project_id("workflow.resumed", run.project_id, user=user, workflow_id=run.id)
        enqueue_advance(run.id)
    return run
