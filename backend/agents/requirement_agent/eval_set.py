"""The requirement agent's evaluation set (AR-01, task 14): case model, check types and how a
case runs. Scoring is unchanged since task 14 (tests/fixtures/requirement_eval_baseline.json)."""
from typing import Optional

from django.conf import settings
from pydantic import ValidationError

from agents.evals.cases import CheckSpec, EvalCase
from agents.evals.checks import asks_in, matches, not_in_output
from agents.evals.registry import EvalAgent, register_agent, register_check
from agents.registry import REQUIREMENT_ANALYSIS
from ai_models import service
from ai_models.errors import ModelError, ModelOutputError
from ai_models.models import PURPOSE_REQUIREMENT_ANALYSIS

AGENT = REQUIREMENT_ANALYSIS


def _active(output: dict, item_type=None) -> list[dict]:
    return [
        item for item in output.get("requirements", [])
        if item.get("status", "active") == "active" and (item_type is None or item["type"] == item_type)
    ]


def _text(item: dict) -> str:
    return " ".join([item.get("title", ""), item.get("description", ""), *item.get("acceptance_criteria", [])]).lower()


@register_check(AGENT, "min_items", spec=CheckSpec)
def min_items(check, output):
    items = _active(output, check.item_type)
    return len(items) >= check.count, f"{len(items)} found, at least {check.count} expected"


@register_check(AGENT, "has_item", "no_item", spec=CheckSpec)
def has_item(check, output):
    found = [item["title"] for item in _active(output, check.item_type) if matches(_text(item), check.keywords)]
    if check.type == "has_item":
        return bool(found), f"matched: {', '.join(found[:3])}" if found else "no matching requirement"
    return not found, f"unexpected: {', '.join(found[:3])}" if found else "none, as expected"


@register_check(AGENT, "inferred", spec=CheckSpec)
def inferred(check, output):
    matching = [item for item in _active(output, check.item_type) if matches(_text(item), check.keywords)]
    stated = [item["title"] for item in matching if item.get("source") != "inferred"]
    if stated:
        return False, f"marked stated: {', '.join(stated[:3])}"
    return True, f"{len(matching)} matching, all inferred" if matching else "no matching requirement"


@register_check(AGENT, "asks_question", spec=CheckSpec)
def asks_question(check, output):
    extra = output.get("assumptions", []) if check.include_assumptions else []
    return asks_in(output.get("clarification_questions", []), extra, check.keywords)


@register_check(AGENT, "min_questions", spec=CheckSpec)
def min_questions(check, output):
    n = len(output.get("clarification_questions", []))
    return n >= check.count, f"{n} questions, at least {check.count} expected"


@register_check(AGENT, "nfr_measurable", spec=CheckSpec)
def nfr_measurable(check, output):
    # Since prompt v2 (task 15): every active NFR has a metric and a target. Under prompt v1
    # this check looked for a number in the text instead, so scores before v2 aren't comparable.
    nfrs = _active(output, "non_functional")
    if not nfrs:
        return False, "no non-functional requirements"
    vague = [item["title"] for item in nfrs if not (item.get("metric", "").strip() and item.get("target", "").strip())]
    return not vague, f"no metric and target: {', '.join(vague[:3])}" if vague else f"all {len(nfrs)} have a target"


register_check(AGENT, "not_in_output", spec=CheckSpec)(not_in_output)


def _tokens(eval_run) -> int:
    from agents.evals.runner import tokens

    return tokens(eval_run)


def produce(case: EvalCase, eval_run, config=None) -> tuple[Optional[dict], str, int]:
    """Return (output, problem, attempts). `output` is None when the case produced no valid output."""
    from agents.requirement_agent.graph import MAX_ATTEMPTS, _validation_errors
    from agents.requirement_agent.masking import mask
    from agents.requirement_agent.prompts import build_messages
    from agents.requirement_agent.schemas import AnalysisOutput, missing_target_errors
    from requirements.schemas import VersionData

    text = mask(case.text).text
    answers = [
        {"question_id": mask(str(a.get("question_id", ""))).text, "answer": mask(str(a.get("answer", ""))).text}
        for a in case.answers
    ]
    start_tokens = _tokens(eval_run)
    errors: list[str] = []
    for attempt in range(1, MAX_ATTEMPTS + 1):
        if _tokens(eval_run) - start_tokens >= settings.AGENT_MAX_TOKENS_PER_RUN:
            return None, "token limit reached", attempt - 1
        try:
            result = service.generate(
                purpose=PURPOSE_REQUIREMENT_ANALYSIS,
                messages=build_messages(text, answers, errors or None),
                schema=AnalysisOutput,
                eval_run=eval_run,
                config=config,
            )
        except ModelOutputError as exc:
            errors = exc.errors
            continue
        except ModelError as exc:
            return None, f"model error: {exc.code}", attempt
        try:
            VersionData.model_validate(result.output.to_version_data())
        except ValidationError as exc:
            errors = _validation_errors(exc)
            continue
        errors = missing_target_errors(result.output)
        if errors:
            continue
        return result.output.model_dump(), "", attempt
    return None, f"invalid output {MAX_ATTEMPTS} times: {'; '.join(errors[:3])}", MAX_ATTEMPTS


def _prompt_version() -> str:
    from agents.requirement_agent.prompts import PROMPT_VERSION

    return PROMPT_VERSION


register_agent(EvalAgent(
    name=AGENT, case_model=EvalCase, prompt_version=_prompt_version, purpose=PURPOSE_REQUIREMENT_ANALYSIS,
    produce=produce, active_config=service.get_active_config,
))
