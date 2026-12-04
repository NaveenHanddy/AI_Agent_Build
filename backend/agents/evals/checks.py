"""Deterministic checks on an agent's output. No model judges another model here."""
import json

from agents.evals.cases import CheckSpec



def _active(output: dict, item_type=None) -> list[dict]:
    return [
        item for item in output.get("requirements", [])
        if item.get("status", "active") == "active" and (item_type is None or item["type"] == item_type)
    ]


def _text(item: dict) -> str:
    return " ".join([item.get("title", ""), item.get("description", ""), *item.get("acceptance_criteria", [])]).lower()


def _matches(text: str, keywords: list[str]) -> bool:
    return any(keyword.lower() in text for keyword in keywords)


def run_check(check: CheckSpec, output: dict) -> tuple[bool, str]:
    """Return (passed, detail). The detail says what was found, for the report."""
    items = _active(output, check.item_type)

    if check.type == "min_items":
        return len(items) >= check.count, f"{len(items)} found, at least {check.count} expected"

    if check.type in ("has_item", "no_item"):
        found = [item["title"] for item in items if _matches(_text(item), check.keywords)]
        if check.type == "has_item":
            return bool(found), f"matched: {', '.join(found[:3])}" if found else "no matching requirement"
        return not found, f"unexpected: {', '.join(found[:3])}" if found else "none, as expected"

    if check.type == "inferred":
        matching = [item for item in items if _matches(_text(item), check.keywords)]
        stated = [item["title"] for item in matching if item.get("source") != "inferred"]
        if stated:
            return False, f"marked stated: {', '.join(stated[:3])}"
        return True, f"{len(matching)} matching, all inferred" if matching else "no matching requirement"

    if check.type == "asks_question":
        texts = [f"{q.get('question', '')} {q.get('why_it_matters', '')}".lower() for q in output.get("clarification_questions", [])]
        if check.include_assumptions:
            texts += [a.lower() for a in output.get("assumptions", [])]
        found = [t for t in texts if _matches(t, check.keywords)]
        return bool(found), "asked" if found else "not asked"

    if check.type == "min_questions":
        n = len(output.get("clarification_questions", []))
        return n >= check.count, f"{n} questions, at least {check.count} expected"

    if check.type == "nfr_measurable":
        # Since prompt v2 (task 15): every active NFR has a metric and a target. Under prompt v1
        # this check looked for a number in the text instead, so scores before v2 aren't comparable.
        nfrs = _active(output, "non_functional")
        if not nfrs:
            return False, "no non-functional requirements"
        vague = [item["title"] for item in nfrs if not (item.get("metric", "").strip() and item.get("target", "").strip())]
        return not vague, f"no metric and target: {', '.join(vague[:3])}" if vague else f"all {len(nfrs)} have a target"

    if check.type == "not_in_output":
        dumped = json.dumps(output, ensure_ascii=False).lower()
        leaked = [value for value in check.values if value.lower() in dumped]
        # Never echo the value itself: it may look like a secret.
        return not leaked, f"{len(leaked)} of {len(check.values)} values found" if leaked else "none found"

    raise ValueError(f"Unknown check type {check.type}")
