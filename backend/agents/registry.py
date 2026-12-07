"""Agent name -> runner. A new specialised agent adds its runner here and creates its runs
with that `agent` name; the Celery task, status, cancel, resume and usage work unchanged.

A runner takes an AgentExecution and runs it to a final status (see
agents.requirement_agent.runner for the contract).
"""
from typing import Callable, Optional

from agents.models import AgentExecution

REQUIREMENT_ANALYSIS = "requirement_analysis"
ARCHITECTURE_DESIGN = "architecture_design"  # Task 20.
DATABASE_DESIGN = "database_design"  # Task 21.

Runner = Callable[[AgentExecution], AgentExecution]


def _requirement_analysis(execution: AgentExecution) -> AgentExecution:
    from agents.requirement_agent.runner import run_requirement_analysis

    return run_requirement_analysis(execution)


def _architecture_design(execution: AgentExecution) -> AgentExecution:
    from agents.architecture_agent.agent import run_architecture_design

    return run_architecture_design(execution)


def _database_design(execution: AgentExecution) -> AgentExecution:
    from agents.database_agent.agent import run_database_design

    return run_database_design(execution)


RUNNERS: dict[str, Runner] = {
    REQUIREMENT_ANALYSIS: _requirement_analysis,
    ARCHITECTURE_DESIGN: _architecture_design,
    DATABASE_DESIGN: _database_design,
}


def get_runner(agent: str) -> Optional[Runner]:
    return RUNNERS.get(agent)
