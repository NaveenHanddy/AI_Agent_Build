import ast
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command
from django.db import IntegrityError
from django.test import override_settings
from pydantic import BaseModel

from agents.models import AgentExecution
from ai_models import registry, service
from ai_models.errors import (
    ModelConfigError,
    ModelError,
    ModelOutputError,
    ModelQuotaExceeded,
    ModelRateLimited,
    ModelRequestError,
    ModelTimeout,
    ModelUnavailable,
)
from ai_models.models import AIModelConfig, AIModelUsage
from ai_models.types import Message
from projects.models import Project

pytestmark = pytest.mark.django_db

REPO = Path(__file__).resolve().parent.parent
PURPOSE = "requirement_analysis"
MESSAGES = [Message("system", "Return JSON."), Message("user", "Made-up test requirement.")]


class Answer(BaseModel):
    title: str
    count: int


@pytest.fixture
def execution(make_user):
    owner = make_user("olivia")
    project = Project.objects.create(name="Shop", owner=owner)
    return AgentExecution.objects.create(project=project, input={"text": "Made-up test text"})


@pytest.fixture
def config(db):
    return AIModelConfig.objects.create(provider="fake", model="fake-model-1", purpose=PURPOSE)


def generate(execution, **kwargs):
    return service.generate(
        purpose=PURPOSE, messages=MESSAGES, schema=Answer, execution=execution, **kwargs
    )


# --- Successful calls -----------------------------------------------------------------


def test_generate_returns_validated_output_and_records_usage(fake_provider, config, execution):
    fake_provider.add_json({"title": "Login", "count": 3}, input_tokens=120, output_tokens=45)

    result = generate(execution)

    assert result.output == Answer(title="Login", count=3)
    usage = AIModelUsage.objects.get()
    assert result.usage == usage
    assert (usage.execution, usage.provider, usage.model, usage.purpose) == (
        execution, "fake", "fake-model-1", PURPOSE,
    )
    assert (usage.input_tokens, usage.output_tokens) == (120, 45)
    assert usage.status == "success" and usage.error_code == ""
    assert usage.duration_ms >= 0


def test_duration_is_measured(fake_provider, config, execution, monkeypatch):
    clock = iter([10.0, 10.25])
    monkeypatch.setattr(service.time, "monotonic", lambda: next(clock))
    fake_provider.add_json({"title": "x", "count": 1})

    assert generate(execution).usage.duration_ms == 250


def test_provider_receives_configured_model_messages_and_default_timeout(fake_provider, config, execution):
    fake_provider.add_json({"title": "x", "count": 1})

    with override_settings(AI_MODEL_TIMEOUT_SECONDS=42):
        generate(execution)

    (call,) = fake_provider.calls
    assert call.model == "fake-model-1"
    assert call.messages == MESSAGES
    assert call.schema is Answer
    assert call.timeout == 42


def test_caller_can_override_timeout(fake_provider, config, execution):
    fake_provider.add_json({"title": "x", "count": 1})

    generate(execution, timeout=5)

    assert fake_provider.calls[0].timeout == 5


@override_settings(AI_MODEL_MAX_RETRIES=0)
def test_every_call_is_recorded(fake_provider, config, execution):
    fake_provider.add_json({"title": "a", "count": 1}).add_timeout().add_text("nope")

    generate(execution)
    with pytest.raises(ModelError):
        generate(execution)
    with pytest.raises(ModelError):
        generate(execution)

    assert sorted(AIModelUsage.objects.values_list("status", flat=True)) == ["error", "error", "success"]


# --- Bad output -----------------------------------------------------------------------


def test_bad_json_raises_readable_error_and_is_recorded(fake_provider, config, execution):
    fake_provider.add_text("Sure! Here is the JSON: {", input_tokens=80, output_tokens=12)

    with pytest.raises(ModelOutputError) as info:
        generate(execution)

    assert info.value.code == "invalid_output"
    assert info.value.temporary is False
    assert info.value.message == "The model did not return valid JSON."
    assert info.value.errors[0].startswith("Invalid JSON")
    usage = AIModelUsage.objects.get()
    assert (usage.status, usage.error_code) == ("error", "invalid_output")
    assert (usage.input_tokens, usage.output_tokens) == (80, 12)


def test_schema_mismatch_lists_each_problem(fake_provider, config, execution):
    fake_provider.add_json({"count": "many"})

    with pytest.raises(ModelOutputError) as info:
        generate(execution)

    assert info.value.message == "The model output does not match the expected schema."
    assert any(e.startswith("title:") for e in info.value.errors)
    assert any(e.startswith("count:") for e in info.value.errors)
    assert AIModelUsage.objects.get().error_code == "invalid_output"


def test_json_that_is_not_an_object_is_rejected(fake_provider, config, execution):
    fake_provider.add_json(["title", "count"])

    with pytest.raises(ModelOutputError):
        generate(execution)


# --- Provider failures ----------------------------------------------------------------


@override_settings(AI_MODEL_MAX_RETRIES=0)
@pytest.mark.parametrize(
    "script,error_type,code,temporary",
    [
        ("add_timeout", ModelTimeout, "timeout", True),
        ("add_rate_limit", ModelRateLimited, "rate_limited", True),
        ("add_unavailable", ModelUnavailable, "unavailable", True),
    ],
)
def test_provider_failures_raise_typed_errors_and_are_recorded(
    fake_provider, config, execution, script, error_type, code, temporary
):
    getattr(fake_provider, script)()

    with pytest.raises(error_type) as info:
        generate(execution)

    assert info.value.code == code
    assert info.value.temporary is temporary
    usage = AIModelUsage.objects.get()
    assert (usage.status, usage.error_code, usage.input_tokens, usage.output_tokens) == ("error", code, 0, 0)


def test_unexpected_provider_exception_is_still_recorded(fake_provider, config, execution, monkeypatch):
    def explode(*args):
        raise RuntimeError("boom")

    monkeypatch.setattr(fake_provider, "generate", explode)

    with pytest.raises(RuntimeError):
        generate(execution)

    usage = AIModelUsage.objects.get()
    assert (usage.status, usage.error_code) == ("error", "unexpected_error")


# --- Configuration --------------------------------------------------------------------


def test_missing_config_tells_user_to_run_seed_command(fake_provider, execution):
    with pytest.raises(ModelConfigError) as info:
        generate(execution)

    assert "seed_model_config" in info.value.message
    assert fake_provider.calls == []
    assert not AIModelUsage.objects.exists()


def test_inactive_config_is_ignored(fake_provider, execution):
    AIModelConfig.objects.create(provider="fake", model="old", purpose=PURPOSE, active=False)

    with pytest.raises(ModelConfigError):
        generate(execution)


def test_active_config_is_used_over_inactive_ones(fake_provider, execution):
    AIModelConfig.objects.create(provider="fake", model="old", purpose=PURPOSE, active=False)
    AIModelConfig.objects.create(provider="fake", model="new", purpose=PURPOSE, active=True)
    fake_provider.add_json({"title": "x", "count": 1})

    generate(execution)

    assert fake_provider.calls[0].model == "new"


def test_only_one_active_config_per_purpose(config):
    with pytest.raises(IntegrityError):
        AIModelConfig.objects.create(provider="fake", model="other", purpose=PURPOSE)


def test_unknown_provider_is_a_config_error(execution):
    AIModelConfig.objects.create(provider="openai", model="some-model", purpose=PURPOSE)

    with pytest.raises(ModelConfigError) as info:
        generate(execution)

    assert "openai" in info.value.message
    assert not AIModelUsage.objects.exists()


def test_registry_has_no_real_providers_in_tests():
    assert set(registry.PROVIDERS) == {"fake"}


# --- seed_model_config ----------------------------------------------------------------


def seed(**options):
    out = StringIO()
    call_command("seed_model_config", stdout=out, **options)
    return out.getvalue()


def active_configs():
    return list(AIModelConfig.objects.filter(active=True).values_list("purpose", "provider", "model"))


@override_settings(OPENAI_MODEL="model-from-env")
def test_seed_creates_config_from_openai_model_setting(db):
    output = seed()

    assert "Configured" in output
    assert active_configs() == [(PURPOSE, "openai", "model-from-env")]


@override_settings(OPENAI_MODEL="model-from-env")
def test_seed_is_safe_to_run_twice(db):
    seed()
    output = seed()

    assert "Already configured" in output
    assert AIModelConfig.objects.count() == 1


@override_settings(OPENAI_MODEL="model-a")
def test_seed_switches_model_and_can_switch_back(db):
    seed()
    seed(model="model-b")
    assert active_configs() == [(PURPOSE, "openai", "model-b")]

    seed()

    assert active_configs() == [(PURPOSE, "openai", "model-a")]
    assert AIModelConfig.objects.count() == 2


@override_settings(OPENAI_MODEL="  ")
def test_seed_without_model_fails_clearly(db):
    with pytest.raises(CommandError, match="OPENAI_MODEL"):
        seed()

    assert not AIModelConfig.objects.exists()


# --- Import boundary (CLAUDE.md: only ai_models/ may import a provider SDK) ----------------

PROVIDER_SDKS = {
    "openai", "anthropic", "ollama", "mistralai", "cohere", "google",
    "langchain_openai", "langchain_anthropic", "langchain_community", "langchain_ollama",
}


def _imported_roots(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(), filename=str(path))
    roots = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            roots.add(node.module.split(".")[0])
    return roots


def test_only_ai_models_imports_provider_sdks():
    ai_models_dir = REPO / "backend" / "ai_models"
    offenders = [
        f"{path.relative_to(REPO)}: {sorted(_imported_roots(path) & PROVIDER_SDKS)}"
        for folder in (REPO / "backend", REPO / "tests")
        for path in folder.rglob("*.py")
        if ai_models_dir not in path.parents and _imported_roots(path) & PROVIDER_SDKS
    ]

    assert offenders == []


# --- Retries (docs/ARCHITECTURE.md: up to 3 retries with backoff for temporary errors) ---


def test_temporary_errors_are_retried_until_success(fake_provider, config, execution, sleeps):
    fake_provider.add_timeout().add_rate_limit().add_json({"title": "ok", "count": 1})

    result = generate(execution)

    assert result.output.title == "ok"
    assert len(fake_provider.calls) == 3
    assert len(sleeps) == 2
    assert list(AIModelUsage.objects.order_by("id").values_list("status", "error_code")) == [
        ("error", "timeout"), ("error", "rate_limited"), ("success", ""),
    ]


def test_gives_up_after_three_retries_with_last_error(fake_provider, config, execution, sleeps):
    for _ in range(3):
        fake_provider.add_unavailable()
    fake_provider.add_timeout()
    fake_provider.add_json({"title": "never reached", "count": 1})

    with pytest.raises(ModelTimeout):
        generate(execution)

    assert len(fake_provider.calls) == 4
    assert len(sleeps) == 3
    assert AIModelUsage.objects.filter(status="error").count() == 4


@pytest.mark.parametrize(
    "error",
    [
        ModelOutputError("bad", ["x"]),
        ModelConfigError("no key"),
        ModelQuotaExceeded("no quota"),
        ModelRequestError("rejected"),
    ],
    ids=lambda e: e.code,
)
def test_permanent_errors_are_not_retried(fake_provider, config, execution, sleeps, error):
    fake_provider.add_error(error).add_json({"title": "never reached", "count": 1})

    with pytest.raises(type(error)):
        generate(execution)

    assert len(fake_provider.calls) == 1
    assert sleeps == []
    assert AIModelUsage.objects.get().error_code == error.code


@override_settings(AI_MODEL_MAX_RETRIES=0)
def test_retries_can_be_turned_off(fake_provider, config, execution, sleeps):
    fake_provider.add_timeout().add_json({"title": "never reached", "count": 1})

    with pytest.raises(ModelTimeout):
        generate(execution)

    assert len(fake_provider.calls) == 1
    assert sleeps == []


@override_settings(AI_MODEL_MAX_RETRIES=1)
def test_retry_count_comes_from_settings(fake_provider, config, execution):
    fake_provider.add_timeout().add_timeout().add_json({"title": "never reached", "count": 1})

    with pytest.raises(ModelTimeout):
        generate(execution)

    assert len(fake_provider.calls) == 2


def test_backoff_grows_and_is_capped(monkeypatch):
    monkeypatch.setattr(service.random, "uniform", lambda low, high: high)
    error = ModelTimeout("slow")

    delays = [service.retry_delay(attempt, error) for attempt in range(1, 8)]

    assert delays[:3] == [1.0, 2.0, 4.0]
    assert delays == sorted(delays)
    assert max(delays) == service.RETRY_MAX_SECONDS


def test_backoff_has_jitter(monkeypatch):
    monkeypatch.setattr(service.random, "uniform", lambda low, high: low)

    assert service.retry_delay(3, ModelTimeout("slow")) == 2.0


def test_retry_after_is_honoured_and_capped(fake_provider, config, execution, sleeps):
    fake_provider.add_error(ModelRateLimited("slow down", retry_after=7))
    fake_provider.add_error(ModelRateLimited("slow down", retry_after=600))
    fake_provider.add_json({"title": "ok", "count": 1})

    generate(execution)

    assert sleeps == [7, service.RETRY_MAX_SECONDS]


def test_default_registry_has_openai_and_never_the_fake_provider():
    providers = registry.default_providers()

    # Task 14b: every built-in platform is registered (keys are checked when a provider is used).
    from django.conf import settings

    assert {"openai", "anthropic", "gemini", "groq"} <= set(providers) == set(settings.MODEL_PROVIDERS)
    assert all(provider.name == name for name, provider in providers.items())
    assert "fake" not in providers
