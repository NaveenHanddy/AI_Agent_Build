"""Run the Requirement Analysis Agent for one agent_executions row.

Task 8 calls this from a Celery task; until then it runs in-process.
"""
import logging

from django.utils import timezone

from agents.models import AgentExecution
from agents.requirement_agent.graph import build_graph
from agents.requirement_agent.prompts import PROMPT_VERSION
from ai_models.errors import ModelError
from ai_models.models import PURPOSE_REQUIREMENT_ANALYSIS
from ai_models.service import get_active_config
from requirements.models import ProjectRequirement

logger = logging.getLogger(__name__)

# Keys of the graph state saved on the execution after every step. Only masked text is in it.
SAVED_STATE_KEYS = ("text", "answers", "mask_counts", "attempts", "output", "errors", "version_id", "failure")


def run_requirement_analysis(execution: AgentExecution) -> AgentExecution:
    """Run the analysis. Never raises for an expected failure: the run is marked failed with a
    readable `error`, and no version is saved."""
    execution.status = AgentExecution.Status.RUNNING
    execution.started_at = timezone.now()
    execution.finished_at = None
    execution.error = ""
    execution.prompt_version = PROMPT_VERSION
    execution.save(update_fields=["status", "started_at", "finished_at", "error", "prompt_version", "updated_at"])

    try:
        config = get_active_config(PURPOSE_REQUIREMENT_ANALYSIS)
        execution.model = f"{config.provider}/{config.model}"
        execution.save(update_fields=["model", "updated_at"])

        source_input = ProjectRequirement.objects.filter(
            pk=execution.input.get("source_input_id"), project_id=execution.project_id
        ).first()
        if source_input is None:
            return _finish(execution, failure="The requirement input for this run was not found.")

        def on_step(name, state):
            execution.step = name
            execution.state = {k: state.get(k) for k in SAVED_STATE_KEYS if k in state}
            execution.save(update_fields=["step", "state", "updated_at"])

        final = build_graph(execution, source_input, on_step).invoke({})
    except ModelError as exc:
        return _finish(execution, failure=exc.message)
    except Exception:
        logger.exception("Requirement analysis %s crashed", execution.pk)
        return _finish(execution, failure="An unexpected error occurred during the analysis.")

    return _finish(execution, failure=final.get("failure"))


def _finish(execution: AgentExecution, failure) -> AgentExecution:
    execution.status = AgentExecution.Status.FAILED if failure else AgentExecution.Status.SUCCEEDED
    execution.error = failure or ""
    execution.finished_at = timezone.now()
    execution.save(update_fields=["status", "error", "finished_at", "updated_at"])
    return execution
