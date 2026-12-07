"""The Architecture Design Agent (FR-005, task 20; docs/DESIGN_AGENTS.md)."""
from agents.architecture_agent.prompts import PROMPT_VERSION, SYSTEM_PROMPT, render
from agents.architecture_agent.schemas import ArchitectureOutput
from agents.design_agent.runner import DesignAgentSpec, run_design_agent
from agents.registry import ARCHITECTURE_DESIGN
from ai_models.models import PURPOSE_ARCHITECTURE_DESIGN


def _sources(execution) -> dict:
    return {"requirement_version_id": execution.input.get("requirement_version_id")}


def _requirement_version(execution, sources):
    from requirements.models import RequirementVersion

    return RequirementVersion.objects.get(pk=sources["requirement_version_id"], project_id=execution.project_id)


def _checks(execution, output: dict, sources: dict) -> list[str]:
    from designs.services import validate_content

    _, errors = validate_content("architecture", output, _requirement_version(execution, sources))
    return errors


def _save(execution, output: dict, sources: dict):
    from designs.services import create_design

    return create_design(
        project=execution.project, kind="architecture", content=output,
        requirement_version=_requirement_version(execution, sources),
        created_by=execution.created_by or execution.project.owner, execution=execution,
    )


SPEC = DesignAgentSpec(
    agent=ARCHITECTURE_DESIGN, kind="architecture", purpose=PURPOSE_ARCHITECTURE_DESIGN, prompt_version=PROMPT_VERSION,
    system_prompt=SYSTEM_PROMPT, schema=ArchitectureOutput, sources=_sources, render=render, checks=_checks, save=_save,
)


def run_architecture_design(execution):
    return run_design_agent(SPEC, execution)
