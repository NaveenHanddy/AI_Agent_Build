"""Task 14b: Anthropic (Claude), Google Gemini, Groq and any OpenAI-compatible platform.
Requests go through the real SDKs into a mock HTTP transport: nothing leaves the machine."""
import copy
import json
from io import StringIO

import httpx2
import pytest
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from pydantic import BaseModel

from ai_models import registry, service
from ai_models.errors import (
    ModelConfigError,
    ModelOutputError,
    ModelQuotaExceeded,
    ModelRateLimited,
    ModelRequestError,
    ModelTimeout,
    ModelUnavailable,
)
from ai_models.models import AIModelConfig, AIModelUsage
from ai_models.providers.anthropic_provider import AnthropicProvider
from ai_models.providers.openai_compatible import OpenAICompatibleProvider
from ai_models.types import Message
from tests.test_settings import BASE_ENV, _load_settings

KEY = "sk-test-provider-key-not-real-42"
SECRET_BODY_TEXT = "Made-up requirement echoed back by the platform"
MESSAGES = [Message("system", "Return JSON."), Message("user", "Made-up test requirement.")]


class Answer(BaseModel):
    title: str
    count: int


class Transport:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests: list[httpx2.Request] = []

    def __call__(self, request):
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        status, body, headers = reply if len(reply) == 3 else (*reply, {})
        return httpx2.Response(status, json=body, headers=headers)


def client(transport):
    return httpx2.Client(transport=httpx2.MockTransport(transport))


def providers_with(**changes):
    """settings.MODEL_PROVIDERS with keys set (and any entries changed or added)."""
    providers = copy.deepcopy(settings.MODEL_PROVIDERS)
    for name in ("anthropic", "gemini", "groq"):
        providers[name]["api_key"] = KEY
    for name, value in changes.items():
        providers[name] = value
    return providers


@pytest.fixture(autouse=True)
def keys():
    with override_settings(MODEL_PROVIDERS=providers_with()):
        yield


# --- Anthropic ----------------------------------------------------------------------------------


def claude_body(text, stop_reason="end_turn", input_tokens=30, output_tokens=8):
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": "claude-test",
        "content": [{"type": "text", "text": text}] if text is not None else [],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
    }


def claude_error(error_type, message=SECRET_BODY_TEXT):
    return {"type": "error", "error": {"type": error_type, "message": message}}


def anthropic(*replies):
    transport = Transport(*replies)
    return AnthropicProvider(http_client=client(transport)), transport


def test_anthropic_success_and_request_shape():
    provider, transport = anthropic((200, claude_body('{"title": "Login", "count": 2}', input_tokens=41, output_tokens=9)))

    output, usage = provider.generate(MESSAGES, Answer, "claude-test", 23)

    assert output == Answer(title="Login", count=2)
    assert (usage.input_tokens, usage.output_tokens) == (41, 9)
    (request,) = transport.requests
    assert request.url.path.endswith("/v1/messages")
    # The SDK sends the key as x-api-key or as a bearer token, depending on its version.
    assert KEY in (request.headers.get("x-api-key"), request.headers.get("authorization", "").removeprefix("Bearer "))
    body = json.loads(request.content)
    assert body["model"] == "claude-test"
    assert body["system"] == "Return JSON."
    assert body["messages"] == [{"role": "user", "content": "Made-up test requirement."}]
    assert body["max_tokens"] == settings.AI_MODEL_MAX_OUTPUT_TOKENS
    fmt = body["output_config"]["format"]
    assert fmt["type"] == "json_schema"
    assert set(fmt["schema"]["properties"]) == {"title", "count"}
    assert fmt["schema"]["additionalProperties"] is False
    assert request.extensions["timeout"]["read"] == 23


@pytest.mark.parametrize("body,message", [
    (claude_body('{"title": "x"', stop_reason="max_tokens"), "incomplete"),
    (claude_body("", stop_reason="refusal"), "declined"),
    (claude_body(None), "no text"),
    (claude_body("not json"), "valid JSON"),
    (claude_body('{"title": "x"}'), "does not match"),
])
def test_anthropic_bad_output_is_an_output_error_with_tokens(body, message):
    provider, _ = anthropic((200, body))

    with pytest.raises(ModelOutputError) as info:
        provider.generate(MESSAGES, Answer, "claude-test", 30)

    assert message in info.value.message
    assert info.value.usage.input_tokens == 30


@pytest.mark.parametrize("status,error_type,expected", [
    (401, "authentication_error", ModelConfigError),
    (403, "permission_error", ModelConfigError),
    (404, "not_found_error", ModelConfigError),
    (400, "invalid_request_error", ModelRequestError),
    (402, "billing_error", ModelQuotaExceeded),
    (400, "billing_error", ModelQuotaExceeded),
    (500, "api_error", ModelUnavailable),
    (529, "overloaded_error", ModelUnavailable),
])
def test_anthropic_errors_map_to_model_errors(status, error_type, expected):
    provider, _ = anthropic((status, claude_error(error_type)))

    with pytest.raises(expected) as info:
        provider.generate(MESSAGES, Answer, "claude-test", 30)

    assert SECRET_BODY_TEXT not in info.value.message


def test_anthropic_rate_limit_reads_retry_after():
    provider, _ = anthropic((429, claude_error("rate_limit_error"), {"retry-after": "7"}))

    with pytest.raises(ModelRateLimited) as info:
        provider.generate(MESSAGES, Answer, "claude-test", 30)

    assert info.value.retry_after == 7
    assert info.value.temporary


@pytest.mark.parametrize("exc,expected", [
    (httpx2.ReadTimeout("slow"), ModelTimeout),
    (httpx2.ConnectError("down"), ModelUnavailable),
])
def test_anthropic_network_failures(exc, expected):
    provider, _ = anthropic(exc)
    with pytest.raises(expected):
        provider.generate(MESSAGES, Answer, "claude-test", 30)


def test_anthropic_missing_key_fails_before_any_request():
    provider, transport = anthropic((200, claude_body('{"title": "x", "count": 1}')))
    blank = {**settings.MODEL_PROVIDERS["anthropic"], "api_key": "  "}

    with override_settings(MODEL_PROVIDERS=providers_with(anthropic=blank)):
        with pytest.raises(ModelConfigError, match="ANTHROPIC_API_KEY"):
            provider.generate(MESSAGES, Answer, "claude-test", 30)
    assert transport.requests == []


def test_anthropic_logs_have_no_key_or_body(caplog):
    provider, _ = anthropic((400, claude_error("invalid_request_error"), {"request-id": "req_claude_1"}))

    with pytest.raises(ModelRequestError):
        provider.generate(MESSAGES, Answer, "claude-test", 30)

    assert "req_claude_1" in caplog.text
    assert KEY not in caplog.text and SECRET_BODY_TEXT not in caplog.text


# --- OpenAI-compatible platforms (Gemini, Groq, custom) --------------------------------------------


def chat_body(text, finish_reason="stop", prompt_tokens=20, completion_tokens=6, refusal=None, choices=True):
    return {
        "id": "chat_test",
        "object": "chat.completion",
        "created": 0,
        "model": "test-model",
        "choices": [
            {"index": 0, "message": {"role": "assistant", "content": text, "refusal": refusal}, "finish_reason": finish_reason, "logprobs": None}
        ] if choices else [],
        "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens, "total_tokens": prompt_tokens + completion_tokens},
    }


def chat_error(code=None, message=SECRET_BODY_TEXT):
    return {"error": {"message": message, "type": "error", "code": code, "param": None}}


def compatible(name, *replies):
    transport = Transport(*replies)
    return OpenAICompatibleProvider(name, http_client=client(transport)), transport


def test_gemini_uses_its_endpoint_key_and_json_schema():
    provider, transport = compatible("gemini", (200, chat_body('{"title": "Login", "count": 3}', prompt_tokens=50, completion_tokens=12)))

    output, usage = provider.generate(MESSAGES, Answer, "gemini-test", 19)

    assert output == Answer(title="Login", count=3)
    assert (usage.input_tokens, usage.output_tokens) == (50, 12)
    (request,) = transport.requests
    assert str(request.url) == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    body = json.loads(request.content)
    assert body["model"] == "gemini-test"
    assert body["messages"] == [
        {"role": "system", "content": "Return JSON."},
        {"role": "user", "content": "Made-up test requirement."},
    ]
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "Answer", "schema": Answer.model_json_schema(), "strict": False},
    }
    assert body["max_tokens"] == settings.AI_MODEL_MAX_OUTPUT_TOKENS
    assert request.extensions["timeout"]["read"] == 19


def test_groq_defaults_to_json_object_with_the_schema_in_the_prompt():
    provider, transport = compatible("groq", (200, chat_body('{"title": "x", "count": 1}')))

    provider.generate(MESSAGES, Answer, "groq-test", 30)

    (request,) = transport.requests
    assert str(request.url) == "https://api.groq.com/openai/v1/chat/completions"
    body = json.loads(request.content)
    assert body["response_format"] == {"type": "json_object"}
    first = body["messages"][0]
    assert first["role"] == "system" and json.dumps(Answer.model_json_schema()) in first["content"]
    assert body["messages"][1:] == [
        {"role": "system", "content": "Return JSON."},
        {"role": "user", "content": "Made-up test requirement."},
    ]


def test_custom_platform_uses_its_own_url_label_and_mode():
    mistral = {
        "kind": "openai_compatible", "label": "Mistral", "key_setting": "AI_PROVIDER_MISTRAL_API_KEY",
        "api_key": KEY, "base_url": "https://api.mistral.example/v1", "json_mode": "json_object",
    }
    with override_settings(MODEL_PROVIDERS=providers_with(mistral=mistral)):
        provider, transport = compatible("mistral", (200, chat_body('{"title": "x", "count": 1}')), (401, chat_error()))
        provider.generate(MESSAGES, Answer, "mistral-test", 30)
        with pytest.raises(ModelConfigError, match="Mistral rejected the API key"):
            provider.generate(MESSAGES, Answer, "mistral-test", 30)

    assert str(transport.requests[0].url) == "https://api.mistral.example/v1/chat/completions"


@pytest.mark.parametrize("body,message", [
    (chat_body('{"title": "x"', finish_reason="length"), "incomplete"),
    (chat_body(None, refusal="I can't help with that."), "no text"),
    (chat_body(None, choices=False), "no answer"),
    (chat_body("not json"), "valid JSON"),
    (chat_body('{"count": 1}'), "does not match"),
])
def test_compatible_bad_output_is_an_output_error(body, message):
    provider, _ = compatible("gemini", (200, body))
    with pytest.raises(ModelOutputError) as info:
        provider.generate(MESSAGES, Answer, "gemini-test", 30)
    assert message in info.value.message


@pytest.mark.parametrize("status,expected", [
    (401, ModelConfigError), (404, ModelConfigError), (400, ModelRequestError), (500, ModelUnavailable), (503, ModelUnavailable),
])
def test_compatible_errors_map_to_model_errors(status, expected):
    provider, _ = compatible("gemini", (status, chat_error()))
    with pytest.raises(expected) as info:
        provider.generate(MESSAGES, Answer, "gemini-test", 30)
    assert SECRET_BODY_TEXT not in info.value.message


def test_compatible_errors_name_the_platform():
    provider, _ = compatible("gemini", (403, chat_error()))
    with pytest.raises(ModelConfigError, match="Google Gemini rejected the API key"):
        provider.generate(MESSAGES, Answer, "gemini-test", 30)


def test_groq_rate_limit_reads_retry_after():
    provider, _ = compatible("groq", (429, chat_error("rate_limit_exceeded"), {"retry-after": "4"}))
    with pytest.raises(ModelRateLimited) as info:
        provider.generate(MESSAGES, Answer, "groq-test", 30)
    assert info.value.retry_after == 4


def test_compatible_missing_key_names_the_setting():
    provider, transport = compatible("gemini", (200, chat_body('{"title": "x", "count": 1}')))
    blank = {**settings.MODEL_PROVIDERS["gemini"], "api_key": ""}
    with override_settings(MODEL_PROVIDERS=providers_with(gemini=blank)):
        with pytest.raises(ModelConfigError, match="Set GEMINI_API_KEY in .env to use provider 'gemini'"):
            provider.generate(MESSAGES, Answer, "gemini-test", 30)
    assert transport.requests == []


def test_compatible_provider_that_is_not_configured():
    provider, _ = compatible("nowhere")
    with pytest.raises(ModelConfigError, match="not configured"):
        provider.generate(MESSAGES, Answer, "x", 30)


def test_compatible_logs_have_no_key_or_body(caplog):
    provider, _ = compatible("groq", (400, chat_error("bad"), {"x-request-id": "req_groq_1"}))
    with pytest.raises(ModelRequestError):
        provider.generate(MESSAGES, Answer, "groq-test", 30)
    assert "Groq request failed" in caplog.text and "req_groq_1" in caplog.text
    assert KEY not in caplog.text and SECRET_BODY_TEXT not in caplog.text


# --- Through the model service --------------------------------------------------------------------


@pytest.mark.django_db
def test_service_records_usage_for_another_platform(monkeypatch):
    from agents.models import AgentExecution
    from django.contrib.auth import get_user_model
    from projects.models import Project

    provider, _ = anthropic((200, claude_body('{"title": "ok", "count": 1}', input_tokens=70, output_tokens=15)))
    monkeypatch.setitem(registry.PROVIDERS, "anthropic", provider)
    AIModelConfig.objects.create(provider="anthropic", model="claude-test", purpose="requirement_analysis")
    owner = get_user_model().objects.create_user(username="olivia", email="olivia@example.com", password="x-Long-Pass-1")
    execution = AgentExecution.objects.create(project=Project.objects.create(name="P", owner=owner))

    result = service.generate(purpose="requirement_analysis", messages=MESSAGES, schema=Answer, execution=execution)

    assert result.output.title == "ok"
    usage = AIModelUsage.objects.get()
    assert (usage.provider, usage.model, usage.input_tokens, usage.output_tokens) == ("anthropic", "claude-test", 70, 15)


@pytest.mark.django_db
def test_unknown_provider_names_the_known_ones():
    AIModelConfig.objects.create(provider="nowhere", model="m", purpose="requirement_analysis")
    with pytest.raises(ModelConfigError, match="Known providers: fake"):
        service.generate(purpose="requirement_analysis", messages=MESSAGES, schema=Answer, eval_run=object())


# --- Settings -----------------------------------------------------------------------------------------


def load(monkeypatch, tmp_path, **env):
    for name in ("AI_PROVIDERS", "GEMINI_API_KEY", "GROQ_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_JSON_MODE", "GROQ_JSON_MODE",
                 "GEMINI_BASE_URL", "GROQ_BASE_URL", "AI_PROVIDER", "AI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    return _load_settings(monkeypatch, tmp_path, **BASE_ENV, **env)


def test_built_in_providers_and_defaults(monkeypatch, tmp_path):
    s = load(monkeypatch, tmp_path, GEMINI_API_KEY="g-key")
    providers = s["MODEL_PROVIDERS"]
    assert {"openai", "anthropic", "gemini", "groq"} <= set(providers)
    assert providers["gemini"]["api_key"] == "g-key"
    assert providers["gemini"]["base_url"] == "https://generativelanguage.googleapis.com/v1beta/openai"
    assert (providers["gemini"]["json_mode"], providers["groq"]["json_mode"]) == ("json_schema", "json_object")
    assert (s["AI_PROVIDER"], s["AI_MODEL"]) == ("openai", "")
    assert "api_key" not in providers["openai"]  # OpenAI keeps reading OPENAI_API_KEY


def test_custom_providers_come_from_the_environment(monkeypatch, tmp_path):
    s = load(
        monkeypatch, tmp_path,
        AI_PROVIDERS="mistral, openrouter",
        AI_PROVIDER_MISTRAL_BASE_URL="https://api.mistral.example/v1/",
        AI_PROVIDER_MISTRAL_API_KEY="m-key",
        AI_PROVIDER_MISTRAL_LABEL="Mistral",
        AI_PROVIDER_OPENROUTER_BASE_URL="https://openrouter.example/api/v1",
        AI_PROVIDER_OPENROUTER_JSON_MODE="json_object",
    )
    mistral, openrouter = s["MODEL_PROVIDERS"]["mistral"], s["MODEL_PROVIDERS"]["openrouter"]
    assert mistral == {
        "kind": "openai_compatible", "label": "Mistral", "key_setting": "AI_PROVIDER_MISTRAL_API_KEY",
        "api_key": "m-key", "base_url": "https://api.mistral.example/v1", "json_mode": "json_schema",
    }
    assert (openrouter["label"], openrouter["api_key"], openrouter["json_mode"]) == ("openrouter", "", "json_object")


@pytest.mark.parametrize("env,message", [
    ({"AI_PROVIDERS": "local", "AI_PROVIDER_LOCAL_BASE_URL": "http://localhost:11434/v1"}, "https"),
    ({"AI_PROVIDERS": "nourl"}, "BASE_URL is required"),
    ({"AI_PROVIDERS": "Bad-Name"}, "not a valid name"),
    ({"AI_PROVIDERS": "gemini"}, "already a provider"),
    ({"AI_PROVIDERS": "x", "AI_PROVIDER_X_BASE_URL": "https://x.example", "AI_PROVIDER_X_JSON_MODE": "xml"}, "json_schema or json_object"),
    ({"GROQ_JSON_MODE": "strict"}, "json_schema or json_object"),
    ({"GEMINI_BASE_URL": "http://insecure.example"}, "https"),
])
def test_bad_provider_settings_fail_clearly(monkeypatch, tmp_path, env, message):
    with pytest.raises(ImproperlyConfigured, match=message):
        load(monkeypatch, tmp_path, **env)


# --- seed_model_config and evals -----------------------------------------------------------------------


def seed(*args):
    out = StringIO()
    call_command("seed_model_config", *args, stdout=out)
    return out.getvalue()


@pytest.mark.django_db
def test_seed_with_another_provider():
    seed("--provider", "gemini", "--model", "gemini-test")
    config = AIModelConfig.objects.get(active=True)
    assert (config.provider, config.model) == ("gemini", "gemini-test")


@pytest.mark.django_db
@override_settings(AI_PROVIDER="groq", AI_MODEL="groq-test")
def test_seed_defaults_come_from_ai_provider_and_ai_model():
    seed()
    config = AIModelConfig.objects.get(active=True)
    assert (config.provider, config.model) == ("groq", "groq-test")


@pytest.mark.django_db
@override_settings(AI_PROVIDER="anthropic", AI_MODEL="", OPENAI_MODEL="gpt-test")
def test_openai_model_is_not_used_for_other_providers():
    with pytest.raises(CommandError, match="No model name given"):
        seed()


@pytest.mark.django_db
def test_seed_refuses_unknown_providers():
    with pytest.raises(CommandError, match="Unknown provider 'nowhere'. Known providers: anthropic, gemini, groq, openai"):
        seed("--provider", "nowhere", "--model", "m")
    assert not AIModelConfig.objects.exists()


@pytest.mark.django_db
def test_evals_can_compare_another_model_without_changing_the_active_one(fake_provider):
    from agents.evals import runner

    active = AIModelConfig.objects.create(provider="fake", model="fake-analyst", purpose="requirement_analysis")
    fake_entry = {"kind": "openai_compatible", "label": "Fake", "key_setting": "", "api_key": "", "base_url": "https://fake.example", "json_mode": "json_schema"}
    fake_provider.add_text("not json").add_text("still not json")

    with override_settings(MODEL_PROVIDERS=providers_with(fake=fake_entry)):
        run = runner.run_evals("requirement_analysis", ["tea_shop"], provider="fake", model="other-model")

    assert (run.provider, run.model) == ("fake", "other-model")
    assert [c.model for c in fake_provider.calls] == ["other-model", "other-model"]
    assert set(AIModelUsage.objects.values_list("model", flat=True)) == {"other-model"}
    active.refresh_from_db()
    assert active.active and AIModelConfig.objects.count() == 1


@pytest.mark.django_db
def test_eval_model_override_needs_both_values_and_a_known_provider():
    from agents.evals import runner

    with pytest.raises(ValueError, match="both"):
        runner.model_config("requirement_analysis", provider="gemini")
    with pytest.raises(ValueError, match="Unknown provider"):
        runner.model_config("requirement_analysis", provider="nowhere", model="m")
    config = runner.model_config("requirement_analysis", provider="gemini", model="gemini-test")
    assert (config.pk, config.provider, config.model) == (None, "gemini", "gemini-test")


@pytest.mark.django_db
def test_eval_command_rejects_half_an_override(fake_provider):
    AIModelConfig.objects.create(provider="fake", model="fake-analyst", purpose="requirement_analysis")
    with pytest.raises(CommandError, match="both --provider and --model"):
        call_command("run_agent_evals", "--provider", "gemini", "--yes", stdout=StringIO())
    assert fake_provider.calls == []
