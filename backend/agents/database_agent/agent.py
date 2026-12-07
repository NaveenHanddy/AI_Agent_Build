"""The Database Design Agent (FR-006, task 21; docs/DESIGN_AGENTS.md). The consistency review
(designs.database_checks) is fed back to the agent once, like any invalid output."""
from agents.database_agent.prompts import PROMPT_VERSION, SYSTEM_PROMPT, render
from agents.database_agent.schemas import DatabaseOutput
from agents.design_agent.runner import DesignAgentSpec, base_design_id, run_design_agent, update_problems
from agents.registry import DATABASE_DESIGN
from ai_models.models import PURPOSE_DATABASE_DESIGN


def _sources(execution) -> dict:
    upstream = (execution.input.get("upstream") or {}).get("architecture") or {}
    return {
        "requirement_version_id": execution.input.get("requirement_version_id"),
        "architecture_version_id": upstream.get("design_version_id") or execution.input.get("architecture_version_id"),
        "base_design_id": base_design_id(execution, "database"),
    }


def _versions(execution, sources):
    from designs.models import DesignVersion
    from requirements.models import RequirementVersion

    requirement = RequirementVersion.objects.get(pk=sources["requirement_version_id"], project_id=execution.project_id)
    architecture = DesignVersion.objects.get(
        pk=sources["architecture_version_id"], project_id=execution.project_id, kind="architecture"
    )
    return requirement, architecture


def _checks(execution, output: dict, sources: dict) -> list[str]:
    from designs.services import validate_content

    requirement, architecture = _versions(execution, sources)
    _, errors = validate_content("database", output, requirement, architecture)
    return errors + update_problems(execution, "database", output, sources)


def _save(execution, output: dict, sources: dict):
    from designs.models import DesignVersion
    from designs.services import create_design

    requirement, architecture = _versions(execution, sources)
    return create_design(
        project=execution.project, kind="database", content=output, requirement_version=requirement,
        architecture_version=architecture, created_by=execution.created_by or execution.project.owner,
        execution=execution,
        based_on=DesignVersion.objects.get(pk=sources["base_design_id"]) if sources.get("base_design_id") else None,
    )


SPEC = DesignAgentSpec(
    agent=DATABASE_DESIGN, kind="database", purpose=PURPOSE_DATABASE_DESIGN, prompt_version=PROMPT_VERSION,
    system_prompt=SYSTEM_PROMPT, schema=DatabaseOutput, sources=_sources, render=render, checks=_checks, save=_save,
)


def run_database_design(execution):
    return run_design_agent(SPEC, execution)
