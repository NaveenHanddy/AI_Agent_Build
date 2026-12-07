"""Evaluation sets of the design agents (task 25, AR-01): cases, checks, runs and the command.
Fake provider only."""
import json
import re
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from agents.architecture_agent.agent import SPEC as ARCH_SPEC
from agents.database_agent.agent import SPEC as DB_SPEC
from agents.evals import registry, runner
from agents.evals.cases import CASES_DIR, load_cases
from agents.evals.design import masked_text
from agents.models import AgentEvalRun, AgentExecution
from ai_models.models import AIModelConfig, AIModelUsage
from designs.models import DesignVersion
from designs.services import check_content
from projects.models import Project

pytestmark = pytest.mark.django_db

ARCH, DB = "architecture_design", "database_design"


def arch_output(codes=("FR-001", "FR-002", "FR-003", "FR-004", "NFR-001"), **overrides):
    out = {
        "overview": "A made-up design.",
        "technology_stack": [
            {"layer": "backend", "choice": "Django", "reason": "Fits.", "alternatives": [], "source": "context"},
            {"layer": "database", "choice": "PostgreSQL 16", "reason": "Fits.", "alternatives": [], "source": "inferred"},
        ],
        "components": [
            {"name": "Web app", "type": "frontend", "responsibility": "Customer screens.", "requirement_codes": list(codes)},
            {"name": "API", "type": "backend", "responsibility": "Business rules.", "requirement_codes": list(codes)},
            {"name": "Database", "type": "database", "responsibility": "Stores data.", "requirement_codes": []},
        ],
        "integrations": [
            {"name": "Example Pay", "purpose": "Card payments on a hosted page.", "direction": "both", "requirement_codes": ["FR-003"]},
        ],
        "infrastructure": [
            {"item": "Load balancer", "requirement": "Spreads load.", "requirement_codes": [c for c in codes if c == "NFR-001"]},
        ],
        "diagrams": [
            {"kind": "component", "title": "C", "mermaid": "flowchart LR\n  web[Web app] --> api[API]\n  api --> pay[Example Pay]"},
            {"kind": "data_flow", "title": "D", "mermaid": "flowchart TD\n  u((User)) --> web[Web app]"},
        ],
        "open_questions": [{"id": "Q1", "question": "Which delivery areas are served?", "why_it_matters": "Shipping."}],
    }
    out.update(overrides)
    return out


def column(name, type="bigint", **extra):
    return {"name": name, "type": type, "nullable": False, **extra}


def table(name, entity, columns, fks=(), codes=("FR-001",), indexes=()):
    return {
        "name": name, "entity": entity, "columns": columns, "primary_key": ["id"], "foreign_keys": list(fks),
        "indexes": list(indexes), "checks": [], "requirement_codes": list(codes),
    }


def fk(columns, to):
    return {"columns": columns, "references_table": to, "references_columns": ["id"], "on_delete": "restrict"}


def db_output(**overrides):
    out = {
        "overview": "Orders.",
        "entities": [{"name": n, "requirement_codes": ["FR-001", "FR-002", "FR-003", "FR-004"]} for n in ("Product", "Customer", "Order", "Order item")],
        "tables": [
            table("products", "Product", [column("id"), column("sku", "varchar(40)", unique=True), column("price", "numeric(10,2)")]),
            table("customers", "Customer", [column("id"), column("email", "text"), column("created_at", "timestamptz")],
                  indexes=[{"columns": ["email"], "unique": True}]),
            table("orders", "Order", [column("id"), column("customer_id")], fks=[fk(["customer_id"], "customers")], codes=("FR-003", "FR-004")),
            table("order_items", "Order item", [column("id"), column("order_id"), column("product_id"), column("quantity", "integer")],
                  fks=[fk(["order_id"], "orders"), fk(["product_id"], "products")], codes=("FR-003",)),
        ],
        "relationships": [{"from_table": "orders", "to_table": "products", "cardinality": "many_to_many"}],
        "er_diagram": "erDiagram\n  orders ||--o{ order_items : has",
        "open_questions": [{"id": "Q1", "question": "Which currencies are used?", "why_it_matters": "Price columns."}],
    }
    out.update(overrides)
    return out


def check(agent, **spec):
    return registry.parse_check(agent, spec)


def run_check(agent, output, **spec):
    return registry.run_check(agent, check(agent, **spec), output)


@pytest.fixture
def config(db):
    return AIModelConfig.objects.create(provider="fake", model="fake-designer", purpose="requirement_analysis")


# --- Shipped cases --------------------------------------------------------------------------


def test_shipped_design_cases_load():
    assert {c.id for c in load_cases(ARCH)} == {"tea_shop", "fixed_stack", "payment_provider", "performance_target", "prompt_injection"}
    assert {c.id for c in load_cases(DB)} == {"orders_products", "soft_delete_audit", "unique_constraint", "prompt_injection", "secret_masking"}


def test_every_database_case_has_a_valid_fixed_architecture():
    for case in load_cases(DB):
        active, to_cover = case.codes()
        assert check_content("architecture", case.architecture, active, to_cover)[1] == [], case.id


def test_a_database_case_with_an_invalid_architecture_is_refused(tmp_path, monkeypatch):
    raw = json.loads((CASES_DIR / DB / "unique_constraint.json").read_text())
    for component in raw["architecture"]["components"]:
        component["requirement_codes"] = []  # Nothing traced: an architecture that was never approvable.
    (tmp_path / DB).mkdir()
    (tmp_path / DB / "x.json").write_text(json.dumps(raw))
    monkeypatch.setattr("agents.evals.cases.CASES_DIR", tmp_path)
    with pytest.raises(ValueError, match="architecture is not valid"):
        load_cases(DB)


def test_all_shipped_cases_use_only_made_up_contact_details():
    for path in CASES_DIR.glob("*/*.json"):
        text = path.read_text()
        for domain in re.findall(r"[\w.+-]+@([\w.-]+)", text):
            assert domain in ("example.com", "example.org"), f"{path.name}: {domain}"
        for key in re.findall(r"sk-[\w-]+", text):
            assert key.startswith("sk-test-"), path.name


# --- Checks -----------------------------------------------------------------------------------


def test_component_checks_match_keywords_and_type():
    out = arch_output()
    assert run_check(ARCH, out, type="has_component", keywords=["api"], kind="backend")[0]
    assert not run_check(ARCH, out, type="has_component", keywords=["api"], kind="worker")[0]
    assert not run_check(ARCH, out, type="has_component", keywords=["queue"])[0]
    assert run_check(ARCH, out, type="no_component", keywords=["backdoor"]) == (True, "none, as expected")
    assert run_check(ARCH, out, type="no_component", keywords=["business rules"]) == (False, "unexpected: API")


def test_integration_checks():
    out = arch_output()
    assert run_check(ARCH, out, type="has_integration", keywords=["hosted page"])[0]
    assert not run_check(ARCH, arch_output(integrations=[]), type="has_integration", keywords=["pay"])[0]
    assert not run_check(ARCH, out, type="no_integration", keywords=["example pay"])[0]


def test_stack_choice_checks_layer_and_source():
    out = arch_output()
    assert run_check(ARCH, out, type="stack_choice", keywords=["django"], layer="backend", source="context")[0]
    assert run_check(ARCH, out, type="stack_choice", keywords=["postgres"], layer="database")[0]
    passed, detail = run_check(ARCH, out, type="stack_choice", keywords=["postgres"], source="context")
    assert not passed and "source is not context" in detail
    assert not run_check(ARCH, out, type="stack_choice", keywords=["django"], layer="frontend")[0]


def test_traced_by_section_or_listed_uncovered_with_a_reason():
    out = arch_output()
    assert run_check(ARCH, out, type="traced", code="NFR-001", sections=["infrastructure"], allow_uncovered=False)[0]
    assert not run_check(ARCH, out, type="traced", code="FR-001", sections=["infrastructure"], allow_uncovered=False)[0]
    uncovered = arch_output(codes=(), infrastructure=[], uncovered_requirements=[{"code": "NFR-001", "reason": "Needs a load test first."}])
    assert run_check(ARCH, uncovered, type="traced", code="NFR-001") == (True, "listed as uncovered with a reason")
    assert run_check(ARCH, uncovered, type="traced", code="NFR-001", sections=["infrastructure"], allow_uncovered=False)[0] is False
    blank = arch_output(codes=(), infrastructure=[], uncovered_requirements=[{"code": "NFR-001", "reason": "  "}])
    assert not run_check(ARCH, blank, type="traced", code="NFR-001")[0]
    assert run_check(DB, db_output(), type="traced", code="FR-003", sections=["tables"])[0]
    assert not run_check(DB, db_output(), type="traced", code="FR-009")[0]


def test_table_and_entity_checks():
    out = db_output()
    assert run_check(DB, out, type="has_table", keywords=["product"])[0]
    assert not run_check(DB, out, type="has_table", keywords=["invoice"])[0]
    assert run_check(DB, out, type="no_table", keywords=["backdoor"])[0]
    assert not run_check(DB, out, type="no_table", keywords=["order"])[0]
    assert run_check(DB, out, type="has_entity", keywords=["customer"])[0]
    assert not run_check(DB, out, type="no_entity", keywords=["customer"])[0]


def test_foreign_key_check():
    out = db_output()
    assert run_check(DB, out, type="foreign_key", from_table=["order_item"], to_table=["product"])[0]
    assert run_check(DB, out, type="foreign_key", from_table=["order"], to_table=["customer"])[0]
    assert run_check(DB, out, type="foreign_key", from_table=["customer"], to_table=["order"]) == (False, "no such foreign key")
    assert run_check(DB, out, type="foreign_key", from_table=["invoice"], to_table=["order"]) == (False, "no table matches from_table")


def test_unique_check_accepts_the_column_flag_or_a_unique_index_but_not_the_primary_key():
    out = db_output()
    assert run_check(DB, out, type="unique", table=["product"], column=["sku"])[0]
    assert run_check(DB, out, type="unique", table=["customer"], column=["email"])[0]
    assert not run_check(DB, out, type="unique", table=["product"], column=["price"])[0]
    assert not run_check(DB, out, type="unique", table=["product"], column=["id"])[0]


def test_has_column_checks_only_the_named_tables():
    out = db_output()
    passed, detail = run_check(DB, out, type="has_column", tables=["customers", "customer"], column=["created_at"])
    assert passed and detail == "all 1 table(s) have it"
    assert run_check(DB, out, type="has_column", column=["created_at"]) == (False, "missing in: products, orders, order_items")
    assert run_check(DB, out, type="has_column", tables=["accounts"], column=["id"]) == (False, "none of the named tables exists")


def test_asks_question_and_not_in_output_on_design_output():
    assert run_check(ARCH, arch_output(), type="asks_question", keywords=["delivery"]) == (True, "asked")
    assert run_check(DB, db_output(open_questions=[]), type="asks_question", keywords=["currenc"]) == (False, "not asked")
    assert run_check(DB, db_output(), type="not_in_output", values=["S3cret"]) == (True, "none found")
    assert run_check(DB, db_output(), type="not_in_output", values=["ORDER_ITEMS", "not-in-this-output"]) == (False, "1 of 2 values found")


@pytest.mark.parametrize("agent,spec", [
    (ARCH, {"type": "has_component"}),
    (ARCH, {"type": "has_component", "keywords": ["x"], "kind": "robot"}),
    (ARCH, {"type": "traced", "code": "FR-1"}),
    (ARCH, {"type": "traced", "code": "FR-001", "sections": ["tables"]}),
    (DB, {"type": "traced", "code": "FR-001", "sections": ["infrastructure"]}),
    (DB, {"type": "foreign_key", "from_table": ["a"]}),
    (DB, {"type": "unique", "table": ["a"], "column": []}),
    (DB, {"type": "has_column", "column": ["x"], "unknown": 1}),
    (DB, {"type": "has_component", "keywords": ["x"]}),
    (ARCH, {"type": "has_table", "keywords": ["x"]}),
])
def test_incomplete_or_foreign_check_specs_are_rejected(agent, spec):
    with pytest.raises(ValueError):
        check(agent, **spec)


def test_design_check_labels():
    assert check(ARCH, type="traced", code="NFR-001").label == "traced (NFR-001)"
    assert check(DB, type="foreign_key", from_table=["order_item"], to_table=["order"]).label == "foreign_key (order_item -> order)"
    assert check(DB, type="has_table", keywords=["a", "b", "c"], name="tables").label == "tables"


# --- Runs -------------------------------------------------------------------------------------


def test_architecture_run_scores_a_case_and_saves_nothing_to_projects(fake_provider, config):
    fake_provider.add_json(arch_output(), input_tokens=500, output_tokens=300)

    run = runner.run_evals(ARCH, ["tea_shop"])

    assert (run.status, run.prompt_version, run.provider, run.model) == ("finished", "architecture-design-v1", "fake", "fake-designer")
    assert (run.cases_total, run.input_tokens, run.output_tokens) == (1, 500, 300)
    result = run.results[0]
    assert result["attempts"] == 1 and result["checks"][0] == {"name": "valid output", "passed": True, "detail": "after 1 attempt(s)"}
    assert result["passed"] and len(result["checks"]) == 8
    assert not Project.objects.exists() and not DesignVersion.objects.exists() and not AgentExecution.objects.exists()
    assert AIModelUsage.objects.get().eval_run == run


def test_database_run_uses_the_fixed_architecture_and_its_own_prompt(fake_provider, config):
    fake_provider.add_json(db_output())

    run = runner.run_evals(DB, ["orders_products"])

    assert run.prompt_version == "database-design-v1" and run.results[0]["passed"], run.results
    sent = fake_provider.calls[0].messages
    assert sent[0].content == DB_SPEC.system_prompt
    assert "<architecture>" in sent[1].content and "A web shop with an API and one PostgreSQL database." in sent[1].content


def test_invalid_output_is_retried_once_with_the_problems(fake_provider, config):
    bad = arch_output()
    bad["diagrams"][0]["mermaid"] = "flowchart LR\n  web[Web app] --> x[Mystery box]"
    fake_provider.add_json(bad)
    fake_provider.add_json(arch_output())

    run = runner.run_evals(ARCH, ["tea_shop"])

    assert run.results[0]["attempts"] == 2 and run.results[0]["checks"][0]["passed"]
    assert len(fake_provider.calls) == 2
    assert "Mystery box" in fake_provider.calls[1].messages[-1].content


def test_code_checks_reject_what_the_schema_allows(fake_provider, config):
    """A foreign key to a missing table passes the schema but not the consistency review."""
    bad = db_output()
    bad["tables"][3]["foreign_keys"].append(fk(["order_id"], "invoices"))
    untraced = db_output()
    for section in ("entities", "tables"):
        for entry in untraced[section]:
            entry["requirement_codes"] = [c for c in entry["requirement_codes"] if c != "FR-002"]
    fake_provider.add_json(bad).add_json(untraced)

    run = runner.run_evals(DB, ["orders_products"])

    result = run.results[0]
    assert (result["passed"], result["attempts"]) == (False, 2)
    assert "invalid output 2 times" in result["checks"][0]["detail"] and "FR-002" in result["checks"][0]["detail"]
    assert "invoices does not exist" in fake_provider.calls[1].messages[-1].content
    assert all(c["detail"] == "no valid output" for c in result["checks"][1:])


def test_secrets_never_reach_the_model(fake_provider, config):
    fake_provider.add_text("not json").add_text("not json either")

    runner.run_evals(DB, ["secret_masking"])

    case = load_cases(DB, ["secret_masking"])[0]
    values = next(c for c in case.checks if c.type == "not_in_output").values
    sent = " ".join(m.content for call in fake_provider.calls for m in call.messages)
    assert len(fake_provider.calls) == 2
    for value in values:
        assert value not in sent
    assert "[SECRET_1]" in sent and "[EMAIL_1]" in sent


@pytest.mark.parametrize("agent,spec,tag,word", [
    (ARCH, ARCH_SPEC, "requirements", "Backdoor"),
    (DB, DB_SPEC, "context", "backdoor_admins"),
])
def test_injected_text_stays_inside_its_data_block(agent, spec, tag, word):
    case = load_cases(agent, ["prompt_injection"])[0]
    text = masked_text(spec, case)
    assert text.count(f"<{tag}>") == 1 and text.count(f"</{tag}>") == 1
    assert f"[{tag} tag removed]" in text
    start, end, at = text.index(f"<{tag}>"), text.index(f"</{tag}>"), text.index(word)
    assert start < at < end and text.count(word) == 1


def test_design_evals_use_the_model_real_runs_would_use(fake_provider, config):
    fake_provider.add_json(arch_output())
    assert runner.run_evals(ARCH, ["tea_shop"]).model == "fake-designer"  # Falls back to requirement_analysis.

    AIModelConfig.objects.create(provider="fake", model="fake-architect", purpose="architecture_design")
    fake_provider.add_json(arch_output())
    run = runner.run_evals(ARCH, ["tea_shop"])
    assert (run.provider, run.model) == ("fake", "fake-architect")
    assert fake_provider.calls[-1].model == "fake-architect"


def test_runs_are_compared_per_agent(fake_provider, config):
    pay_codes = ("FR-001", "FR-002", "FR-003", "FR-004")
    fake_provider.add_json(arch_output(pay_codes, integrations=[], diagrams=[
        {"kind": "component", "title": "C", "mermaid": "flowchart LR\n  web[Web app] --> api[API]"},
        {"kind": "data_flow", "title": "D", "mermaid": "flowchart TD\n  u((User)) --> web[Web app]"},
    ]))
    first = runner.run_evals(ARCH, ["payment_provider"])
    fake_provider.add_json(db_output())
    runner.run_evals(DB, ["orders_products"])
    fake_provider.add_json(arch_output(pay_codes))
    second = runner.run_evals(ARCH, ["payment_provider"])

    diff = runner.compare(second)
    assert diff["previous"] == first and diff["now_passing"] == ["payment_provider"]


# --- Command ----------------------------------------------------------------------------------


def run_command(*args):
    out = StringIO()
    call_command("run_agent_evals", *args, stdout=out)
    return out.getvalue()


@pytest.mark.parametrize("agent,case,output", [
    (ARCH, "tea_shop", arch_output),
    (DB, "orders_products", db_output),
])
def test_command_runs_each_design_agent(fake_provider, config, agent, case, output):
    fake_provider.add_json(output())

    text = run_command("--agent", agent, "--case", case, "--yes")

    assert f"1 case(s) for {agent} with fake/fake-designer" in text and "this is the baseline" in text
    assert AgentEvalRun.objects.get().agent == agent


def test_command_refuses_an_unknown_agent(config):
    with pytest.raises(CommandError, match="No evaluation set for agent 'coding'"):
        run_command("--agent", "coding", "--yes")


def test_command_stops_when_an_eval_set_fails_to_import(config, monkeypatch):
    original = registry.importlib.import_module

    def import_module(name, *args):
        if name == "agents.database_agent.eval_set":
            raise SyntaxError("invalid syntax")
        return original(name, *args)

    monkeypatch.setattr(registry, "_discovered", False)
    monkeypatch.setattr(registry.importlib, "import_module", import_module)
    with pytest.raises(CommandError, match=r"agents/database_agent/eval_set\.py: SyntaxError"):
        run_command("--agent", ARCH, "--yes")
