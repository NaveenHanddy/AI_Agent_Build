"""Pluggable check types (task 25): the requirement agent's scores are unchanged.

tests/fixtures/requirement_eval_baseline.json was recorded with the evaluation code from before
check types were registered per agent: the 10 requirement cases on the fake provider, with
scripted answers that pass and fail every check type, one retry and one case without valid
output. Replaying the same answers must give the same labels, results and details."""
import json
from pathlib import Path

import pytest

from agents.evals import registry, runner
from agents.evals.cases import load_cases
from ai_models.models import AIModelConfig

pytestmark = pytest.mark.django_db

BASELINE = json.loads((Path(__file__).parent / "fixtures" / "requirement_eval_baseline.json").read_text())


def test_requirement_scores_match_the_baseline_recorded_before_the_refactor(fake_provider):
    AIModelConfig.objects.create(provider="fake", model="fake-analyst", purpose="requirement_analysis")
    cases = load_cases("requirement_analysis")
    assert [c.id for c in cases] == [r["case"] for r in BASELINE["results"]]
    for case in cases:
        for response in BASELINE["responses"][case.id]:
            if isinstance(response, str):
                fake_provider.add_text(response)
            else:
                fake_provider.add_json(response)

    run = runner.run_evals("requirement_analysis")

    results = [{k: r[k] for k in ("case", "passed", "attempts", "checks")} for r in run.results]
    assert results == BASELINE["results"]
    assert {"checks_passed": run.checks_passed, "checks_total": run.checks_total, "cases_passed": run.cases_passed} == BASELINE["score"]


def test_requirement_check_types_are_unchanged():
    assert sorted(registry.check_types("requirement_analysis")) == [
        "asks_question", "has_item", "inferred", "min_items", "min_questions", "nfr_measurable", "no_item", "not_in_output",
    ]


def test_check_types_belong_to_their_agent():
    with pytest.raises(ValueError, match="not available for requirement_analysis"):
        registry.parse_check("requirement_analysis", {"type": "has_component", "keywords": ["api"]})
    with pytest.raises(ValueError, match="not available for architecture_design"):
        registry.parse_check("architecture_design", {"type": "has_item", "keywords": ["api"]})


def test_every_agent_with_an_eval_set_is_discovered():
    assert {"requirement_analysis", "architecture_design", "database_design"} <= set(registry.agent_names())


def test_an_eval_set_that_fails_to_import_stops_the_run(tmp_path, monkeypatch):
    package = tmp_path / "broken_agents"
    (package / "fine").mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "fine" / "__init__.py").write_text("")
    (package / "fine" / "eval_set.py").write_text("raise ImportError('a missing module')\n")
    monkeypatch.syspath_prepend(str(tmp_path))

    with pytest.raises(registry.EvalSetError, match=r"broken_agents/fine/eval_set\.py: ImportError: a missing module"):
        registry.discover("broken_agents")
