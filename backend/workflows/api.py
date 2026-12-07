"""Workflow and approval-history endpoints (docs/API.md, task 19). Access goes through
projects.access and workflows.access: 404 for non-members, 403 for a role too low."""
from datetime import datetime
from typing import Literal, Optional

from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce
from ninja import Router, Schema, Status
from ninja.errors import HttpError

from agents.models import AgentExecution
from config.schemas import ErrorOut
from projects.access import Role, get_membership
from projects.schemas import UserRef
from requirements.models import Approval
from workflows.access import get_workflow_for_user
from workflows.models import WorkflowRun
from workflows.services import ACTIVE, WorkflowError, advance, cancel_workflow, resume_workflow, start_workflow
from workflows.subjects import approval_subjects

router = Router(tags=["workflows"])

ERRORS = {401: ErrorOut, 403: ErrorOut, 404: ErrorOut, 409: ErrorOut, 422: ErrorOut}
LIST_LIMIT = 50


class WorkflowIn(Schema):
    template: Literal["design", "design_update"]
    requirement_version_id: int


class ExecutionSummary(Schema):
    id: int
    status: str
    step: str
    error: str
    model: str
    prompt_version: str
    input_hash: str
    started_at: Optional[datetime]
    finished_at: Optional[datetime]
    model_calls: int
    input_tokens: int
    output_tokens: int


class TaskOut(Schema):
    key: str
    kind: str
    agent: str
    depends_on: list[str]
    status: str
    attempts: int
    max_attempts: int
    error: str
    output: dict
    subject: dict = {}
    execution: Optional[ExecutionSummary]


class WorkflowOut(Schema):
    id: int
    project_id: int
    template: str
    status: str
    input: dict
    error: str
    created_by: Optional[UserRef]
    created_at: datetime
    started_at: Optional[datetime]
    finished_at: Optional[datetime]
    tasks: list[TaskOut]


class ApprovalOut(Schema):
    id: int
    kind: str
    decision: str
    comment: str
    user: UserRef
    created_at: datetime
    subject_type: str
    subject_id: int
    subject_number: Optional[int]


def _workflow_out(run: WorkflowRun) -> dict:
    tasks = list(run.tasks.order_by("position"))
    ids = [t.execution_id for t in tasks if t.execution_id]
    executions = {
        e.id: e
        for e in AgentExecution.objects.filter(pk__in=ids).annotate(
            model_calls=Count("model_usage"),
            input_tokens=Coalesce(Sum("model_usage__input_tokens"), 0),
            output_tokens=Coalesce(Sum("model_usage__output_tokens"), 0),
        )
    }
    return {
        "id": run.id,
        "project_id": run.project_id,
        "template": run.template,
        "status": run.status,
        "input": run.input,
        "error": run.error,
        "created_by": run.created_by,
        "created_at": run.created_at,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "tasks": [
            {
                "key": t.key, "kind": t.kind, "agent": t.agent, "depends_on": t.depends_on, "status": t.status,
                "attempts": t.attempts, "max_attempts": t.max_attempts, "error": t.error, "output": t.output,
                "subject": t.subject, "execution": executions.get(t.execution_id),
            }
            for t in tasks
        ],
    }


def _run(action, *args):
    try:
        return action(*args)
    except WorkflowError as exc:
        raise HttpError(exc.status, exc.message) from None


@router.post("/projects/{int:project_id}/workflows", response={202: WorkflowOut, **ERRORS})
def create_workflow(request, project_id: int, data: WorkflowIn):
    """Start a design workflow from the latest approved requirement version (owner or editor)."""
    membership = get_membership(request.auth, project_id, Role.EDITOR)
    run = _run(start_workflow, membership.project, request.auth, data.template,
               {"requirement_version_id": data.requirement_version_id})
    run.refresh_from_db()
    return Status(202, _workflow_out(run))


@router.get("/projects/{int:project_id}/workflows", response={200: list[WorkflowOut], **ERRORS})
def list_workflows(request, project_id: int):
    """Workflow runs of the project, newest first (at most 50)."""
    get_membership(request.auth, project_id)
    runs = WorkflowRun.objects.filter(project_id=project_id).select_related("created_by")[:LIST_LIMIT]
    return Status(200, [_workflow_out(r) for r in runs])


@router.get("/workflows/{int:run_id}", response={200: WorkflowOut, **ERRORS})
def get_workflow(request, run_id: int):
    """The run with its tasks, their executions and errors (the execution log)."""
    run = get_workflow_for_user(request.auth, run_id)
    if run.status in ACTIVE:
        run = advance(run.id)  # Notices runs whose worker died.
    return Status(200, _workflow_out(run))


@router.post("/workflows/{int:run_id}/cancel", response={200: WorkflowOut, **ERRORS})
def cancel(request, run_id: int):
    run = get_workflow_for_user(request.auth, run_id, Role.EDITOR)
    return Status(200, _workflow_out(_run(cancel_workflow, run, request.auth)))


@router.post("/workflows/{int:run_id}/resume", response={202: WorkflowOut, **ERRORS})
def resume(request, run_id: int):
    """Run failed and cancelled steps again; steps that succeeded are kept."""
    run = get_workflow_for_user(request.auth, run_id, Role.EDITOR)
    run = _run(resume_workflow, run, request.auth)
    run.refresh_from_db()
    return Status(202, _workflow_out(run))


@router.get("/projects/{int:project_id}/approvals", response={200: list[ApprovalOut], **ERRORS})
def list_approvals(request, project_id: int):
    """Approval decisions of every kind in the project, newest first."""
    get_membership(request.auth, project_id)
    subjects = approval_subjects()
    in_project = Q()
    for subject_type in subjects:
        in_project |= Q(**{f"{subject_type.approval_field}__{subject_type.project_path}": project_id})
    approvals = Approval.objects.filter(in_project).select_related("user", *(s.approval_field for s in subjects))
    out = []
    for a in approvals:
        subject_type, subject = a.subject_type, a.subject
        out.append({
            "id": a.id, "kind": a.kind, "decision": a.decision, "comment": a.comment, "user": a.user,
            "created_at": a.created_at, "subject_type": subject_type.name, "subject_id": subject.pk,
            "subject_number": subject_type.label(subject),
        })
    return Status(200, out)
