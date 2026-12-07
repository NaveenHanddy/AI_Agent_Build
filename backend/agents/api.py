"""Analysis run endpoints (docs/API.md). Access goes through projects.access and
agents.access: 404 for non-members, 403 for a role too low."""
from datetime import datetime
from typing import Optional

from django.db.models import Count, Sum
from django.db.models.functions import Coalesce
from ninja import Router, Schema, Status
from ninja.errors import HttpError
from pydantic import Field

from agents.access import get_execution_for_user
from agents.models import AgentExecution
from agents.services import (
    AnalysisError,
    cancel_analysis,
    mark_if_interrupted,
    resume_analysis,
    start_analysis,
)
from ai_models.models import AIModelUsage
from config.schemas import ErrorOut
from projects.access import Role, get_membership
from projects.schemas import UserRef

router = Router(tags=["analyses"])

ERRORS = {401: ErrorOut, 403: ErrorOut, 404: ErrorOut, 409: ErrorOut, 422: ErrorOut}


class AnswerIn(Schema):
    question_id: str = Field(min_length=1, max_length=50)
    answer: str = Field(min_length=1, max_length=5000)


class AnalysisIn(Schema):
    source_input_id: Optional[int] = Field(default=None, description="Defaults to the latest submitted text.")
    answers: list[AnswerIn] = Field(default_factory=list, max_length=100)
    fresh: bool = Field(default=False, description="Call the model even if the same input was analysed before.")


class AnalysisOut(Schema):
    id: int
    project_id: int
    status: str
    step: str
    error: str
    source_input_id: Optional[int]
    version_id: Optional[int]
    reused_from_run_id: Optional[int]
    input_hash: str
    model: str
    prompt_version: str
    created_by: Optional[UserRef]
    created_at: datetime
    started_at: Optional[datetime]
    finished_at: Optional[datetime]
    model_calls: int
    input_tokens: int
    output_tokens: int


class UsageTotals(Schema):
    runs: int
    model_calls: int
    input_tokens: int
    output_tokens: int
    duration_ms: int


class UsageRun(Schema):
    id: int
    status: str
    version_id: Optional[int]
    model: str
    prompt_version: str
    created_by: Optional[UserRef]
    created_at: datetime
    started_at: Optional[datetime]
    finished_at: Optional[datetime]
    model_calls: int
    input_tokens: int
    output_tokens: int
    duration_ms: int


class UsageOut(Schema):
    totals: UsageTotals
    runs: list[UsageRun]


USAGE_LIMIT = 100


def _usage(queryset):
    return queryset.aggregate(
        model_calls=Count("id"),
        input_tokens=Coalesce(Sum("input_tokens"), 0),
        output_tokens=Coalesce(Sum("output_tokens"), 0),
        duration_ms=Coalesce(Sum("duration_ms"), 0),
    )


def _analysis_out(execution: AgentExecution) -> dict:
    usage = _usage(AIModelUsage.objects.filter(execution=execution))
    return {
        "id": execution.id,
        "project_id": execution.project_id,
        "status": execution.status,
        "step": execution.step,
        "error": execution.error,
        "source_input_id": execution.input.get("source_input_id"),
        "version_id": (execution.state or {}).get("version_id"),
        "reused_from_run_id": (execution.state or {}).get("reused_from"),
        "input_hash": execution.input_hash,
        "model": execution.model,
        "prompt_version": execution.prompt_version,
        "created_by": execution.created_by,
        "created_at": execution.created_at,
        "started_at": execution.started_at,
        "finished_at": execution.finished_at,
        "model_calls": usage["model_calls"],
        "input_tokens": usage["input_tokens"],
        "output_tokens": usage["output_tokens"],
    }


def _run(action, *args):
    try:
        return action(*args)
    except AnalysisError as exc:
        raise HttpError(exc.status, exc.message)


@router.post("/projects/{int:project_id}/analyses", response={202: AnalysisOut, **ERRORS})
def create_analysis(request, project_id: int, data: AnalysisIn):
    """Start an analysis (owner or editor). Poll GET /analyses/{id} for its status."""
    membership = get_membership(request.auth, project_id, Role.EDITOR)
    answers = [a.model_dump() for a in data.answers]
    execution = _run(start_analysis, membership.project, request.auth, data.source_input_id, answers, data.fresh)
    execution.refresh_from_db()
    return Status(202, _analysis_out(execution))


@router.get("/analyses/{int:execution_id}", response={200: AnalysisOut, **ERRORS})
def get_analysis(request, execution_id: int):
    execution = mark_if_interrupted(get_execution_for_user(request.auth, execution_id))
    return Status(200, _analysis_out(execution))


@router.post("/analyses/{int:execution_id}/cancel", response={200: AnalysisOut, **ERRORS})
def cancel(request, execution_id: int):
    execution = get_execution_for_user(request.auth, execution_id, Role.EDITOR)
    return Status(200, _analysis_out(_run(cancel_analysis, execution, request.auth)))


@router.post("/analyses/{int:execution_id}/resume", response={202: AnalysisOut, **ERRORS})
def resume(request, execution_id: int):
    """Resume a failed, interrupted or cancelled run from its last saved step."""
    execution = get_execution_for_user(request.auth, execution_id, Role.EDITOR)
    execution = _run(resume_analysis, execution, request.auth)
    execution.refresh_from_db()
    return Status(202, _analysis_out(execution))


@router.get("/projects/{int:project_id}/usage", response={200: UsageOut, **ERRORS})
def project_usage(request, project_id: int):
    """Token usage totals and the latest runs, newest first."""
    get_membership(request.auth, project_id)
    runs = list(
        AgentExecution.objects.filter(project_id=project_id)
        .select_related("created_by")
        .annotate(
            model_calls=Count("model_usage"),
            input_tokens=Coalesce(Sum("model_usage__input_tokens"), 0),
            output_tokens=Coalesce(Sum("model_usage__output_tokens"), 0),
            duration_ms=Coalesce(Sum("model_usage__duration_ms"), 0),
        )
        .order_by("-created_at", "-id")[:USAGE_LIMIT]
    )
    for run in runs:
        mark_if_interrupted(run)
        run.version_id = (run.state or {}).get("version_id")
    totals = _usage(AIModelUsage.objects.filter(execution__project_id=project_id))
    totals["runs"] = AgentExecution.objects.filter(project_id=project_id).count()
    return Status(200, {"totals": totals, "runs": runs})
