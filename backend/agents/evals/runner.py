"""Run an agent's evaluation set (AR-01). Each case goes through the same steps as a real run
(mask, prompt, model call with the output schema, validation, one retry with the problems) but
nothing is saved to a project. Model usage is recorded against the eval run."""
import getpass
from typing import Callable, Optional

from django.conf import settings
from django.db.models import Sum
from django.utils import timezone
from pydantic import ValidationError

from agents.evals.cases import EvalCase, load_cases
from agents.evals.checks import run_check
from agents.models import AgentEvalRun
from agents.registry import REQUIREMENT_ANALYSIS
from ai_models import service
from ai_models.errors import ModelError, ModelOutputError
from ai_models.models import PURPOSE_REQUIREMENT_ANALYSIS, AIModelConfig, AIModelUsage

VALID_OUTPUT = "valid output"


def _tokens(eval_run: AgentEvalRun) -> int:
    totals = AIModelUsage.objects.filter(eval_run=eval_run).aggregate(i=Sum("input_tokens"), o=Sum("output_tokens"))
    return (totals["i"] or 0) + (totals["o"] or 0)


def _requirement_output(case: EvalCase, eval_run: AgentEvalRun, config=None) -> tuple[Optional[dict], str, int]:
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


# Agent name -> (prompt version, model purpose, case runner).
def _requirement_prompt_version() -> str:
    from agents.requirement_agent.prompts import PROMPT_VERSION

    return PROMPT_VERSION


EVAL_AGENTS: dict[str, tuple[Callable[[], str], str, Callable]] = {
    REQUIREMENT_ANALYSIS: (_requirement_prompt_version, PURPOSE_REQUIREMENT_ANALYSIS, _requirement_output),
}


def evaluate_case(case: EvalCase, eval_run: AgentEvalRun, produce: Callable, config=None) -> dict:
    before = _tokens(eval_run)
    output, problem, attempts = produce(case, eval_run, config)
    checks = [{"name": VALID_OUTPUT, "passed": output is not None, "detail": problem or f"after {attempts} attempt(s)"}]
    for check in case.checks:
        if output is None:
            checks.append({"name": check.label, "passed": False, "detail": "no valid output"})
        else:
            passed, detail = run_check(check, output)
            checks.append({"name": check.label, "passed": passed, "detail": detail})
    return {
        "case": case.id,
        "passed": all(c["passed"] for c in checks),
        "attempts": attempts,
        "tokens": _tokens(eval_run) - before,
        "checks": checks,
    }


def model_config(agent: str, provider: Optional[str] = None, model: Optional[str] = None) -> AIModelConfig:
    """The model an eval run uses: the active configuration, or (to compare models) an unsaved
    one for `provider` and `model`. Real runs are never affected."""
    purpose = EVAL_AGENTS[agent][1]
    if provider is None and model is None:
        return service.get_active_config(purpose)
    if not provider or not model:
        raise ValueError("Give both --provider and --model, or neither.")
    if provider not in settings.MODEL_PROVIDERS:
        known = ", ".join(sorted(settings.MODEL_PROVIDERS))
        raise ValueError(f"Unknown provider '{provider}'. Known providers: {known}.")
    return AIModelConfig(provider=provider, model=model, purpose=purpose, active=False)


def run_evals(
    agent: str = REQUIREMENT_ANALYSIS,
    only: Optional[list[str]] = None,
    on_case=None,
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> AgentEvalRun:
    if agent not in EVAL_AGENTS:
        raise ValueError(f"No evaluation set for agent '{agent}'.")
    prompt_version, purpose, produce = EVAL_AGENTS[agent]
    cases = load_cases(agent, only)
    config = model_config(agent, provider, model)
    try:
        started_by = getpass.getuser()
    except Exception:
        started_by = ""
    eval_run = AgentEvalRun.objects.create(
        agent=agent,
        prompt_version=prompt_version(),
        provider=config.provider,
        model=config.model,
        started_by=started_by,
        cases_total=len(cases),
    )
    results = []
    try:
        for case in cases:
            result = evaluate_case(case, eval_run, produce, config)
            results.append(result)
            if on_case:
                on_case(result)
    except BaseException:
        _finish(eval_run, results, AgentEvalRun.Status.FAILED)
        raise
    return _finish(eval_run, results, AgentEvalRun.Status.FINISHED)


def _finish(eval_run: AgentEvalRun, results: list[dict], status: str) -> AgentEvalRun:
    totals = AIModelUsage.objects.filter(eval_run=eval_run).aggregate(i=Sum("input_tokens"), o=Sum("output_tokens"))
    eval_run.results = results
    eval_run.status = status
    eval_run.cases_passed = sum(r["passed"] for r in results)
    eval_run.checks_total = sum(len(r["checks"]) for r in results)
    eval_run.checks_passed = sum(c["passed"] for r in results for c in r["checks"])
    eval_run.input_tokens = totals["i"] or 0
    eval_run.output_tokens = totals["o"] or 0
    eval_run.finished_at = timezone.now()
    eval_run.save()
    return eval_run


def compare(eval_run: AgentEvalRun) -> Optional[dict]:
    """Compare with the previous finished run of the same agent (any prompt or model)."""
    previous = (
        AgentEvalRun.objects.filter(agent=eval_run.agent, status=AgentEvalRun.Status.FINISHED, id__lt=eval_run.id)
        .order_by("-id")
        .first()
    )
    if previous is None:
        return None
    before = {r["case"]: r["passed"] for r in previous.results}
    now = {r["case"]: r["passed"] for r in eval_run.results}
    common = sorted(set(before) & set(now))
    return {
        "previous": previous,
        "same_cases": set(before) == set(now),
        "score_change": eval_run.score - previous.score,
        "now_passing": [c for c in common if now[c] and not before[c]],
        "now_failing": [c for c in common if before[c] and not now[c]],
    }
