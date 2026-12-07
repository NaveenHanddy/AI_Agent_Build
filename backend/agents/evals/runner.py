"""Run an agent's evaluation set (AR-01). Each case goes through the same steps as a real run
(mask, prompt, model call with the output schema, validation, one retry with the problems) but
nothing is saved to a project. Model usage is recorded against the eval run.

The agents and their check types come from agents.evals.registry: each agent's `eval_set.py`
supplies its case model, checks and the function that runs a case."""
import getpass
from typing import Callable, Optional

from django.conf import settings
from django.db.models import Sum
from django.utils import timezone

from agents.evals import registry
from agents.evals.cases import load_cases
from agents.models import AgentEvalRun
from agents.registry import REQUIREMENT_ANALYSIS
from ai_models.models import AIModelConfig, AIModelUsage

VALID_OUTPUT = "valid output"


def tokens(eval_run: AgentEvalRun) -> int:
    totals = AIModelUsage.objects.filter(eval_run=eval_run).aggregate(i=Sum("input_tokens"), o=Sum("output_tokens"))
    return (totals["i"] or 0) + (totals["o"] or 0)


def evaluate_case(case, eval_run: AgentEvalRun, produce: Callable, config=None, agent: str = REQUIREMENT_ANALYSIS) -> dict:
    before = tokens(eval_run)
    output, problem, attempts = produce(case, eval_run, config)
    checks = [{"name": VALID_OUTPUT, "passed": output is not None, "detail": problem or f"after {attempts} attempt(s)"}]
    for check in case.checks:
        if output is None:
            checks.append({"name": check.label, "passed": False, "detail": "no valid output"})
        else:
            passed, detail = registry.run_check(agent, check, output)
            checks.append({"name": check.label, "passed": passed, "detail": detail})
    return {
        "case": case.id,
        "passed": all(c["passed"] for c in checks),
        "attempts": attempts,
        "tokens": tokens(eval_run) - before,
        "checks": checks,
    }


def model_config(agent: str, provider: Optional[str] = None, model: Optional[str] = None) -> AIModelConfig:
    """The model an eval run uses: the active configuration, or (to compare models) an unsaved
    one for `provider` and `model`. Real runs are never affected. The active configuration is
    chosen as the agent's real runs choose it (the design agents fall back to the requirement
    analysis model), and the run saves the provider and model it resolves to."""
    eval_agent = registry.get_agent(agent)
    purpose = eval_agent.purpose
    if provider is None and model is None:
        return eval_agent.active_config(purpose)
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
    eval_agent = registry.get_agent(agent)
    cases = load_cases(agent, only)
    config = model_config(agent, provider, model)
    try:
        started_by = getpass.getuser()
    except Exception:
        started_by = ""
    eval_run = AgentEvalRun.objects.create(
        agent=agent,
        prompt_version=eval_agent.prompt_version(),
        provider=config.provider,
        model=config.model,
        started_by=started_by,
        cases_total=len(cases),
    )
    results = []
    try:
        for case in cases:
            result = evaluate_case(case, eval_run, eval_agent.produce, config, agent)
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
