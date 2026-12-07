"""Run the Requirement Analysis Agent for one agent_executions row.

The Celery task agents.tasks.run_analysis calls this. A run is taken only from `pending`
(a duplicate delivery finds it running or finished and does nothing). Every status write
afterwards requires the run to still be `running`, so a cancel is never overwritten.
"""
import logging

from celery.exceptions import SoftTimeLimitExceeded
from django.db import transaction
from django.utils import timezone

from agents.models import AgentExecution
from agents.requirement_agent.graph import RunStopped, build_graph
from agents.requirement_agent.prompts import PROMPT_VERSION
from audit.services import record_for_project_id
from ai_models.errors import ModelError
from ai_models.models import PURPOSE_REQUIREMENT_ANALYSIS
from ai_models.service import get_active_config
from requirements.models import ProjectRequirement

logger = logging.getLogger(__name__)

Status = AgentExecution.Status

# Keys of the graph state saved on the execution after every step. Only masked text is in it.
SAVED_STATE_KEYS = (
    "text", "answers", "mask_counts", "attempts", "output", "errors", "version_id", "input_hash", "reused_from",
    "failure",
)


def _update_running(execution: AgentExecution, **fields) -> None:
    """Write fields only while the run is still running; otherwise stop the run."""
    fields["updated_at"] = timezone.now()
    if not AgentExecution.objects.filter(pk=execution.pk, status=Status.RUNNING).update(**fields):
        raise RunStopped()
    for name, value in fields.items():
        setattr(execution, name, value)


def run_requirement_analysis(execution: AgentExecution) -> AgentExecution:
    """Run (or resume) the analysis. Never raises for an expected failure: the run ends
    succeeded, failed with a readable `error`, or stays cancelled. Only a succeeded run has
    a version."""
    now = timezone.now()
    claimed = AgentExecution.objects.filter(pk=execution.pk, status=Status.PENDING).update(
        status=Status.RUNNING,
        started_at=now,
        finished_at=None,
        error="",
        prompt_version=PROMPT_VERSION,
        updated_at=now,
    )
    execution.refresh_from_db()
    if not claimed:
        return execution  # Cancelled before it started, or already taken by another delivery.

    try:
        config = get_active_config(PURPOSE_REQUIREMENT_ANALYSIS)
        _update_running(execution, model=f"{config.provider}/{config.model}")

        source_input = ProjectRequirement.objects.filter(
            pk=execution.input.get("source_input_id"), project_id=execution.project_id
        ).first()
        if source_input is None:
            return _finish(execution, failure="The requirement input for this run was not found.")

        def before_step(name):
            if not AgentExecution.objects.filter(pk=execution.pk, status=Status.RUNNING).exists():
                raise RunStopped()

        def on_step(name, state):
            saved = {k: state.get(k) for k in SAVED_STATE_KEYS if k in state}
            _update_running(execution, step=name, state=saved)

        # A resumed run continues from its saved state with fresh attempts.
        initial = {**(execution.state or {}), "attempts": 0, "errors": [], "failure": None}
        graph = build_graph(execution, source_input, on_step, before_step)
        final = graph.invoke(initial)
    except RunStopped:
        execution.refresh_from_db()
        return execution
    except SoftTimeLimitExceeded:
        return _finish(execution, failure="The run exceeded its time limit.")
    except ModelError as exc:
        return _finish(execution, failure=exc.message)
    except Exception:
        logger.exception("Requirement analysis %s crashed", execution.pk)
        return _finish(execution, failure="An unexpected error occurred during the analysis.")

    return _finish(execution, failure=final.get("failure"))


def _finish(execution: AgentExecution, failure) -> AgentExecution:
    now = timezone.now()
    status = Status.FAILED if failure else Status.SUCCEEDED
    with transaction.atomic():
        finished = AgentExecution.objects.filter(pk=execution.pk, status=Status.RUNNING).update(
            status=status,
            error=failure or "",
            finished_at=now,
            updated_at=now,
        )
        execution.refresh_from_db()
        if finished:
            # The error text is shown on the run itself; the log keeps only where it stopped.
            details = {"run_id": execution.pk, "step": execution.step}
            if status == Status.SUCCEEDED:
                details["version_id"] = (execution.state or {}).get("version_id")
            record_for_project_id(f"analysis.{status}", execution.project_id, **details)
    return execution
