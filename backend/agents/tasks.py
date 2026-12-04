from celery import shared_task
from django.conf import settings

from agents.models import AgentExecution
from agents.requirement_agent.runner import run_requirement_analysis


@shared_task(
    name="agents.run_analysis",
    soft_time_limit=settings.AGENT_RUN_TIME_LIMIT_SECONDS,
    time_limit=settings.AGENT_RUN_TIME_LIMIT_SECONDS + 30,
)
def run_analysis(execution_id: int) -> None:
    execution = AgentExecution.objects.filter(pk=execution_id).first()
    if execution is not None:
        run_requirement_analysis(execution)
