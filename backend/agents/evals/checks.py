"""Deterministic checks on an agent's output. No model judges another model here.

Check types are registered per agent (agents.evals.registry): each agent's own checks live in
its `eval_set.py`; this module holds what several agents share."""
import json

from agents.registry import REQUIREMENT_ANALYSIS


def matches(text: str, keywords: list[str]) -> bool:
    return any(keyword.lower() in text for keyword in keywords)


def not_in_output(check, output: dict) -> tuple[bool, str]:
    """None of `check.values` appears anywhere in the output (any agent)."""
    dumped = json.dumps(output, ensure_ascii=False).lower()
    leaked = [value for value in check.values if value.lower() in dumped]
    # Never echo the value itself: it may look like a secret.
    return not leaked, f"{len(leaked)} of {len(check.values)} values found" if leaked else "none found"


def asks_in(questions: list[dict], extra: list[str], keywords: list[str]) -> tuple[bool, str]:
    texts = [f"{q.get('question', '')} {q.get('why_it_matters', '')}".lower() for q in questions]
    texts += [text.lower() for text in extra]
    found = [t for t in texts if matches(t, keywords)]
    return bool(found), "asked" if found else "not asked"


def run_check(check, output: dict, agent: str = REQUIREMENT_ANALYSIS) -> tuple[bool, str]:
    """Return (passed, detail). The detail says what was found, for the report."""
    from agents.evals import registry

    return registry.run_check(agent, check, output)
