from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from agents.models import AgentExecution
from agents.registry import get_runner
from audit.services import record_for_project_id

UNKNOWN_AGENT = "This run is for an agent that is not available."


@shared_task(
    name="agents.run_analysis",
    soft_time_limit=settings.AGENT_RUN_TIME_LIMIT_SECONDS,
    time_limit=settings.AGENT_RUN_TIME_LIMIT_SECONDS + 30,
)
def run_analysis(execution_id: int) -> None:
    """Run one agent execution with the runner registered for its `agent`."""
    execution = AgentExecution.objects.filter(pk=execution_id).first()
    if execution is None:
        return
    runner = get_runner(execution.agent)
    if runner is None:
        _fail_unknown_agent(execution)
    else:
        runner(execution)
    # A step of a workflow: the orchestrator takes in the result (workflows.services.advance).
    from workflows.services import on_execution_finished

    on_execution_finished(execution)


def _fail_unknown_agent(execution: AgentExecution) -> None:
    now = timezone.now()
    with transaction.atomic():
        failed = AgentExecution.objects.filter(pk=execution.pk, status=AgentExecution.Status.PENDING).update(
            status=AgentExecution.Status.FAILED, error=UNKNOWN_AGENT, finished_at=now, updated_at=now
        )
        if failed:
            record_for_project_id("analysis.failed", execution.project_id, run_id=execution.pk, step="")
