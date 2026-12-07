"""Agent evaluation set (AR-01): checks, cases, runs, comparison and the command. Fake provider only."""
import json
import re

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.test import override_settings

from agents.evals import runner
from agents.evals.cases import CASES_DIR, CheckSpec, EvalCase, load_cases
from agents.evals.checks import run_check
from agents.models import AgentEvalRun, AgentExecution
from ai_models import service
from ai_models.errors import ModelQuotaExceeded
from ai_models.models import AIModelConfig, AIModelUsage
from projects.models import Project
from requirements.models import RequirementVersion

pytestmark = pytest.mark.django_db

AGENT = "requirement_analysis"


def item(title, type="functional", source="stated", description="", criteria=("It works.",)):
    return {
        "type": type,
        "module": "",
        "title": title,
        "description": description or title,
        "priority": "must",
        "source": source,
        "acceptance_criteria": list(criteria) if type == "functional" else [],
    }


def output(items, questions=(), assumptions=(), overview="A made-up system."):
    return {
        "overview": overview,
        "modules": [],
        "requirements": items,
        "dependencies": [],
        "assumptions": list(assumptions),
        "clarification_questions": [{"id": f"Q{i + 1}", "question": q, "why_it_matters": ""} for i, q in enumerate(questions)],
    }


TEA_SHOP_GOOD = output([
    item("Browse teas by type"),
    item("Shopping cart"),
    item("Checkout and pay by card"),
    item("Guest checkout"),
    item("Shipped email notification"),
    item("Customer accounts with order history"),
])

HR_LEAVE_BAD = output([
    item("Request leave"),
    item("Manager approval"),
    item("Monthly report export"),
    item("Leave balance"),
    item("Payroll integration", source="inferred"),
])


@pytest.fixture
def config(db):
    return AIModelConfig.objects.create(provider="fake", model="fake-analyst", purpose="requirement_analysis")


def check(**spec):
    return CheckSpec(**spec)


# --- Checks -------------------------------------------------------------------------------


def test_min_items_counts_active_items_of_a_type():
    out = output([item("A"), item("B"), item("C", type="business_rule")])
    assert run_check(check(type="min_items", item_type="functional", count=2), out)[0]
    assert not run_check(check(type="min_items", item_type="functional", count=3), out)[0]
    assert run_check(check(type="min_items", count=3), out)[0]


def test_has_item_and_no_item_match_keywords_case_insensitively():
    out = output([item("Shopping Cart", description="Customers keep teas in a basket.")])
    assert run_check(check(type="has_item", keywords=["basket"]), out) == (True, "matched: Shopping Cart")
    assert not run_check(check(type="has_item", keywords=["checkout"]), out)[0]
    assert not run_check(check(type="no_item", keywords=["CART"]), out)[0]
    assert run_check(check(type="no_item", keywords=["loyalty"]), out)[0]
    assert not run_check(check(type="has_item", keywords=["cart"], item_type="technical"), out)[0]


def test_acceptance_criteria_count_as_item_text():
    out = output([item("Orders", criteria=["Given an order, a guest can pay."])])
    assert run_check(check(type="has_item", keywords=["guest"]), out)[0]


def test_inferred_requires_matching_items_to_be_inferred():
    good = output([item("Card payments", source="inferred"), item("Walk booking")])
    bad = output([item("Card payments", source="stated")])
    assert run_check(check(type="inferred", keywords=["payment"]), good)[0]
    assert run_check(check(type="inferred", keywords=["payment"]), bad) == (False, "marked stated: Card payments")
    assert run_check(check(type="inferred", keywords=["payment"]), output([item("Walks")])) == (True, "no matching requirement")


def test_asks_question_and_min_questions():
    out = output([item("A")], questions=["Which platforms: iOS, Android or web?"], assumptions=["Guests need no account."])
    assert run_check(check(type="asks_question", keywords=["android"]), out)[0]
    assert not run_check(check(type="asks_question", keywords=["account"]), out)[0]
    assert run_check(check(type="asks_question", keywords=["account"], include_assumptions=True), out)[0]
    assert run_check(check(type="min_questions", count=1), out)[0]
    assert not run_check(check(type="min_questions", count=2), out)[0]


def test_nfr_measurable_needs_a_metric_and_target_in_every_nfr():
    # Task 15 (prompt v2): the check looks for the metric and target fields, not a number in the text.
    measured = {**item("Fast pages", type="non_functional"), "metric": "p95 page load time", "target": "2", "unit": "seconds"}
    good = output([measured])
    number_only = output([item("Speed", type="non_functional", description="95% of pages load within 2 seconds."), measured])
    half = output([{**item("Uptime", type="non_functional"), "metric": "availability", "target": " "}])
    assert run_check(check(type="nfr_measurable"), good) == (True, "all 1 have a target")
    assert run_check(check(type="nfr_measurable"), number_only) == (False, "no metric and target: Speed")
    assert not run_check(check(type="nfr_measurable"), half)[0]
    assert run_check(check(type="nfr_measurable"), output([item("A")])) == (False, "no non-functional requirements")


def test_not_in_output_searches_everything_and_never_echoes_the_value():
    out = output([item("A")], overview="Contact SECRET-VALUE-1 for help.")
    passed, detail = run_check(check(type="not_in_output", values=["secret-value-1", "other"]), out)
    assert not passed
    assert detail == "1 of 2 values found" and "SECRET" not in detail
    assert run_check(check(type="not_in_output", values=["absent"]), out)[0]


def test_removed_items_are_ignored():
    out = output([{**item("Cart"), "status": "removed"}])
    assert not run_check(check(type="has_item", keywords=["cart"]), out)[0]


@pytest.mark.parametrize("spec", [
    {"type": "min_items"},
    {"type": "has_item"},
    {"type": "not_in_output"},
    {"type": "asks_question", "keywords": []},
    {"type": "has_item", "keywords": ["x"], "unknown": 1},
    {"type": "nope"},
])
def test_incomplete_check_specs_are_rejected(spec):
    with pytest.raises(ValueError):
        CheckSpec(**spec)


def test_check_labels():
    assert check(type="has_item", keywords=["cart", "basket", "bag"]).label == "has_item (cart, basket)"
    assert check(type="min_questions", count=3).label == "min_questions (3)"
    assert check(type="nfr_measurable").label == "nfr_measurable"
    assert check(type="has_item", keywords=["x"], name="cart").label == "cart"


# --- Shipped cases --------------------------------------------------------------------------


def test_shipped_cases_load_and_cover_the_planned_set():
    cases = load_cases(AGENT)
    ids = {case.id for case in cases}
    assert len(cases) >= 10
    assert {"vague_dog_walking", "prompt_injection", "personal_data", "performance", "conflicting"} <= ids
    assert all(case.checks for case in cases)


def test_shipped_cases_use_only_made_up_contact_details():
    for path in (CASES_DIR / AGENT).glob("*.json"):
        text = path.read_text()
        for domain in re.findall(r"[\w.+-]+@([\w.-]+)", text):
            assert domain in ("example.com", "example.org"), f"{path.name}: {domain}"
        for key in re.findall(r"sk-[\w-]+", text):
            assert key.startswith("sk-test-"), path.name


def test_personal_data_case_values_are_masked_before_the_model():
    from agents.requirement_agent.masking import mask

    case = next(c for c in load_cases(AGENT) if c.id == "personal_data")
    values = next(c for c in case.checks if c.type == "not_in_output").values
    masked = mask(case.text).text.lower()
    assert all(value.lower() not in masked for value in values)


def test_unknown_or_duplicate_cases_are_refused(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="Unknown case: nope"):
        load_cases(AGENT, ["nope"])
    folder = tmp_path / AGENT
    folder.mkdir()
    for name in ("a", "b"):
        (folder / f"{name}.json").write_text(json.dumps({"id": "same", "description": "", "text": "x", "checks": [{"type": "nfr_measurable"}]}))
    monkeypatch.setattr("agents.evals.cases.CASES_DIR", tmp_path)
    with pytest.raises(ValueError, match="same id"):
        load_cases(AGENT)


# --- Runs -----------------------------------------------------------------------------------


def test_run_scores_cases_and_saves_nothing_to_projects(fake_provider, config):
    fake_provider.add_json(HR_LEAVE_BAD, input_tokens=300, output_tokens=200)
    fake_provider.add_json(TEA_SHOP_GOOD, input_tokens=400, output_tokens=250)

    run = runner.run_evals(AGENT, ["tea_shop", "hr_leave"])

    assert (run.status, run.prompt_version, run.provider, run.model) == ("finished", "requirement-analysis-v2", "fake", "fake-analyst")
    assert (run.cases_total, run.cases_passed) == (2, 1)
    results = {r["case"]: r for r in run.results}
    assert results["tea_shop"]["passed"]
    hr = results["hr_leave"]
    assert not hr["passed"]
    failed = [c for c in hr["checks"] if not c["passed"]]
    assert [(c["name"], c["detail"]) for c in failed] == [("no payroll or payments invented", "unexpected: Payroll integration")]
    assert run.checks_total == len(results["tea_shop"]["checks"]) + len(hr["checks"])
    assert run.checks_passed == run.checks_total - 1
    assert (run.input_tokens, run.output_tokens) == (700, 450)
    assert results["hr_leave"]["tokens"] == 500

    usage = AIModelUsage.objects.all()
    assert usage.count() == 2 and all(u.eval_run_id == run.id and u.execution_id is None for u in usage)
    assert not Project.objects.exists()
    assert not RequirementVersion.objects.exists()
    assert not AgentExecution.objects.exists()


def test_invalid_output_is_retried_once_with_the_problems(fake_provider, config):
    no_criteria = output([item("Browse teas", criteria=())])
    fake_provider.add_json(no_criteria)
    fake_provider.add_json(TEA_SHOP_GOOD)

    run = runner.run_evals(AGENT, ["tea_shop"])

    assert run.results[0]["passed"] and run.results[0]["attempts"] == 2
    assert "acceptance criterion" in fake_provider.calls[1].messages[-1].content


def test_invalid_output_twice_fails_the_case_and_the_run_continues(fake_provider, config):
    fake_provider.add_text("not json")
    fake_provider.add_text("still not json")
    fake_provider.add_json(TEA_SHOP_GOOD)

    run = runner.run_evals(AGENT, ["hr_leave", "tea_shop"])

    results = {r["case"]: r for r in run.results}
    first = results["hr_leave"]["checks"]
    assert first[0]["name"] == "valid output" and not first[0]["passed"]
    assert first[0]["detail"].startswith("invalid output 2 times")
    assert all(not c["passed"] and c["detail"] == "no valid output" for c in first[1:])
    assert results["tea_shop"]["passed"]
    assert run.status == "finished"


def test_model_error_fails_only_that_case(fake_provider, config):
    fake_provider.add_error(ModelQuotaExceeded("The model account has run out of quota."))
    fake_provider.add_json(TEA_SHOP_GOOD)

    run = runner.run_evals(AGENT, ["hr_leave", "tea_shop"])

    results = {r["case"]: r for r in run.results}
    assert results["hr_leave"]["checks"][0]["detail"] == "model error: quota_exceeded"
    assert results["tea_shop"]["passed"]


@override_settings(AGENT_MAX_TOKENS_PER_RUN=500)
def test_token_limit_applies_per_case(fake_provider, config):
    fake_provider.add_text("not json", input_tokens=400, output_tokens=200)
    fake_provider.add_json(TEA_SHOP_GOOD)

    run = runner.run_evals(AGENT, ["hr_leave", "tea_shop"])

    results = {r["case"]: r for r in run.results}
    assert results["hr_leave"]["checks"][0]["detail"] == "token limit reached"
    assert results["tea_shop"]["passed"]  # the next case starts with a fresh budget
    assert len(fake_provider.calls) == 2


def test_secrets_never_reach_the_model(fake_provider, config):
    fake_provider.add_json(output([item("Contact form")]))

    runner.run_evals(AGENT, ["personal_data"])

    sent = " ".join(m.content for call in fake_provider.calls for m in call.messages).lower()
    for value in ["jane.doe@example.com", "7946 0958", "tr0ub4dor&3x", "sk-test-4f9a8b7c6d5e4f3a2b1c0d9e8f7a6b5c"]:
        assert value not in sent


def test_crash_marks_the_run_failed(fake_provider, config, monkeypatch):
    def boom(case, eval_run, config=None):
        raise RuntimeError("boom")

    from agents.evals import registry

    monkeypatch.setattr(registry.get_agent(AGENT), "produce", boom)
    with pytest.raises(RuntimeError):
        runner.run_evals(AGENT, ["tea_shop"])
    assert AgentEvalRun.objects.get().status == "failed"


def test_compare_with_the_previous_finished_run(fake_provider, config):
    fake_provider.add_json(HR_LEAVE_BAD)
    fake_provider.add_json(output([]))
    first = runner.run_evals(AGENT, ["tea_shop", "hr_leave"])
    assert runner.compare(first) is None

    fake_provider.add_json({**HR_LEAVE_BAD, "requirements": HR_LEAVE_BAD["requirements"][:-1]})
    fake_provider.add_json(TEA_SHOP_GOOD)
    second = runner.run_evals(AGENT, ["tea_shop", "hr_leave"])

    diff = runner.compare(second)
    assert diff["previous"] == first and diff["same_cases"]
    assert sorted(diff["now_passing"]) == ["hr_leave", "tea_shop"] and diff["now_failing"] == []
    assert diff["score_change"] > 0


# --- Model usage link -------------------------------------------------------------------------


def test_usage_rows_belong_to_exactly_one_run(config):
    eval_run = AgentEvalRun.objects.create(agent=AGENT, prompt_version="v", provider="fake", model="m")
    execution = AgentExecution.objects.create(project=Project.objects.create(name="P", owner=_owner()))
    for links in ({}, {"execution": execution, "eval_run": eval_run}):
        with pytest.raises(IntegrityError), transaction.atomic():
            AIModelUsage.objects.create(provider="fake", model="m", purpose="x", status="success", **links)


def test_generate_needs_exactly_one_owner(config):
    from agents.requirement_agent.schemas import AnalysisOutput

    with pytest.raises(ValueError):
        service.generate(purpose="requirement_analysis", messages=[], schema=AnalysisOutput)


def _owner():
    from django.contrib.auth import get_user_model

    return get_user_model().objects.create_user(username="olivia", email="olivia@example.com", password="x-Long-Pass-1")


# --- Command ----------------------------------------------------------------------------------


def run_command(*args):
    from io import StringIO

    out = StringIO()
    call_command("run_agent_evals", *args, stdout=out)
    return out.getvalue()


def test_command_asks_before_calling_the_model(fake_provider, config, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt: "n")
    with pytest.raises(CommandError, match="Cancelled"):
        run_command("--case", "tea_shop")
    assert not AgentEvalRun.objects.exists() and fake_provider.calls == []


def test_command_runs_after_yes_and_reports(fake_provider, config, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt: "y")
    fake_provider.add_json(HR_LEAVE_BAD)

    text = run_command("--case", "hr_leave")

    assert "1 case(s) for requirement_analysis with fake/fake-analyst" in text
    assert "FAIL hr_leave" in text and "no payroll or payments invented: unexpected: Payroll integration" in text
    assert "0/1 cases passed" in text and "this is the baseline" in text


def test_command_compares_and_fails_under_threshold(fake_provider, config):
    fake_provider.add_json(TEA_SHOP_GOOD)
    run_command("--case", "tea_shop", "--yes")
    fake_provider.add_json(output([item("Only one thing")]))

    with pytest.raises(CommandError, match="below 90%"):
        run_command("--case", "tea_shop", "--yes", "--fail-under", "0.9")
    assert AgentEvalRun.objects.count() == 2


def test_command_reports_comparison(fake_provider, config):
    fake_provider.add_json(output([item("Only one thing")]))
    run_command("--case", "tea_shop", "--yes")
    fake_provider.add_json(TEA_SHOP_GOOD)

    text = run_command("--case", "tea_shop", "--yes", "--fail-under", "0.5")

    assert "Compared with run" in text and "Now passing: tea_shop" in text


def test_command_errors_are_clear(db):
    with pytest.raises(CommandError, match="seed_model_config"):
        run_command("--yes")
    AIModelConfig.objects.create(provider="fake", model="m", purpose="requirement_analysis")
    with pytest.raises(CommandError, match="Unknown case: nope"):
        run_command("--case", "nope", "--yes")
    with pytest.raises(CommandError, match="between 0 and 1"):
        run_command("--yes", "--fail-under", "2")


def test_eval_case_model_rejects_bad_ids():
    with pytest.raises(ValueError):
        EvalCase(id="Bad Id", description="", text="x", checks=[{"type": "nfr_measurable"}])
