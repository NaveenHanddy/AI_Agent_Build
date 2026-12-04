"""OpenAI provider tests. Requests go through the real SDK into a mock HTTP transport:
nothing leaves the machine."""
import json

import httpx2
import pytest
from django.test import override_settings
from pydantic import BaseModel

from ai_models.errors import (
    ModelConfigError,
    ModelOutputError,
    ModelQuotaExceeded,
    ModelRateLimited,
    ModelRequestError,
    ModelTimeout,
    ModelUnavailable,
)
from ai_models.providers.openai_provider import OpenAIProvider
from ai_models.types import Message

API_KEY = "sk-test-not-a-real-key-123"
MESSAGES = [Message("system", "Return JSON."), Message("user", "Made-up test requirement.")]
SECRET_BODY_TEXT = "Made-up test requirement echoed by provider"


class Answer(BaseModel):
    title: str
    count: int


def response_body(text, status="completed", input_tokens=12, output_tokens=7, incomplete=None):
    return {
        "id": "resp_test",
        "object": "response",
        "created_at": 0,
        "status": status,
        "model": "test-model",
        "incomplete_details": {"reason": incomplete} if incomplete else None,
        "output": [
            {
                "type": "message",
                "id": "msg_test",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": text, "annotations": []}],
            }
        ]
        if text is not None
        else [],
        "usage": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 0},
        },
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
    }


def error_body(code=None, message=SECRET_BODY_TEXT):
    return {"error": {"message": message, "type": "error", "code": code, "param": None}}


class Transport:
    """Records requests and replies with scripted responses or exceptions."""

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


def make_provider(*replies):
    transport = Transport(*replies)
    provider = OpenAIProvider(http_client=httpx2.Client(transport=httpx2.MockTransport(transport)))
    return provider, transport


@pytest.fixture(autouse=True)
def api_key():
    with override_settings(OPENAI_API_KEY=API_KEY):
        yield


def call(provider, timeout=30):
    return provider.generate(MESSAGES, Answer, "test-model", timeout)


# --- Success --------------------------------------------------------------------------


def test_success_returns_parsed_output_and_tokens():
    provider, transport = make_provider((200, response_body('{"title": "Login", "count": 2}', input_tokens=40, output_tokens=9)))

    output, usage = call(provider)

    assert output == Answer(title="Login", count=2)
    assert (usage.input_tokens, usage.output_tokens) == (40, 9)


def test_request_shape():
    provider, transport = make_provider((200, response_body('{"title": "x", "count": 1}')))

    call(provider, timeout=17)

    (request,) = transport.requests
    assert request.method == "POST"
    assert request.url.path.endswith("/responses")
    assert request.headers["authorization"] == f"Bearer {API_KEY}"
    body = json.loads(request.content)
    assert body["model"] == "test-model"
    assert body["input"] == [
        {"role": "system", "content": "Return JSON."},
        {"role": "user", "content": "Made-up test requirement."},
    ]
    assert body["store"] is False
    fmt = body["text"]["format"]
    assert fmt["type"] == "json_schema" and fmt["name"] == "Answer"
    assert fmt["schema"] == Answer.model_json_schema()
    assert request.extensions["timeout"]["read"] == 17


def test_sdk_does_not_retry_by_itself():
    provider, transport = make_provider((500, error_body()), (200, response_body('{"title": "x", "count": 1}')))

    with pytest.raises(ModelUnavailable):
        call(provider)

    assert len(transport.requests) == 1


# --- Bad output -----------------------------------------------------------------------


def test_invalid_json_is_output_error_with_tokens():
    provider, _ = make_provider((200, response_body("not json", input_tokens=30, output_tokens=4)))

    with pytest.raises(ModelOutputError) as info:
        call(provider)

    assert (info.value.usage.input_tokens, info.value.usage.output_tokens) == (30, 4)


def test_schema_mismatch_is_output_error():
    provider, _ = make_provider((200, response_body('{"title": "x"}')))

    with pytest.raises(ModelOutputError) as info:
        call(provider)

    assert any(e.startswith("count:") for e in info.value.errors)


def test_incomplete_response_is_output_error():
    provider, _ = make_provider((200, response_body('{"title": "x", "cou', status="incomplete", incomplete="max_output_tokens")))

    with pytest.raises(ModelOutputError) as info:
        call(provider)

    assert info.value.message == "The model response was incomplete."
    assert "max_output_tokens" in info.value.errors[0]
    assert info.value.usage.output_tokens == 7


def test_empty_response_is_output_error():
    provider, _ = make_provider((200, response_body(None)))

    with pytest.raises(ModelOutputError):
        call(provider)


def test_failed_response_is_unavailable():
    provider, _ = make_provider((200, response_body(None, status="failed")))

    with pytest.raises(ModelUnavailable):
        call(provider)


# --- Error mapping --------------------------------------------------------------------


@pytest.mark.parametrize(
    "reply,error_type,temporary",
    [
        (httpx2.ReadTimeout("timed out"), ModelTimeout, True),
        (httpx2.ConnectError("refused"), ModelUnavailable, True),
        ((500, error_body()), ModelUnavailable, True),
        ((503, error_body()), ModelUnavailable, True),
        ((429, error_body("rate_limit_exceeded")), ModelRateLimited, True),
        ((429, error_body("insufficient_quota")), ModelQuotaExceeded, False),
        ((401, error_body("invalid_api_key")), ModelConfigError, False),
        ((403, error_body()), ModelConfigError, False),
        ((404, error_body("model_not_found")), ModelConfigError, False),
        ((400, error_body("invalid_request")), ModelRequestError, False),
        ((422, error_body()), ModelRequestError, False),
    ],
    ids=["timeout", "connect", "500", "503", "429", "quota", "401", "403", "404", "400", "422"],
)
def test_errors_map_to_model_errors(reply, error_type, temporary):
    provider, _ = make_provider(reply)

    with pytest.raises(error_type) as info:
        call(provider)

    assert info.value.temporary is temporary
    assert API_KEY not in info.value.message
    assert SECRET_BODY_TEXT not in info.value.message


def test_not_found_names_the_model():
    provider, _ = make_provider((404, error_body("model_not_found")))

    with pytest.raises(ModelConfigError) as info:
        call(provider)

    assert "test-model" in info.value.message


@pytest.mark.parametrize(
    "headers,expected",
    [({"retry-after": "3"}, 3.0), ({"retry-after-ms": "1500"}, 1.5), ({}, None), ({"retry-after": "soon"}, None)],
)
def test_rate_limit_reads_retry_after(headers, expected):
    provider, _ = make_provider((429, error_body("rate_limit_exceeded"), headers))

    with pytest.raises(ModelRateLimited) as info:
        call(provider)

    assert info.value.retry_after == expected


def test_failures_are_logged_without_key_or_body(caplog):
    provider, _ = make_provider((400, error_body("invalid_request"), {"x-request-id": "req_abc"}))

    with pytest.raises(ModelRequestError):
        call(provider)

    assert "req_abc" in caplog.text
    assert API_KEY not in caplog.text
    assert SECRET_BODY_TEXT not in caplog.text


# --- Configuration --------------------------------------------------------------------


@pytest.mark.parametrize("key", ["", "   "])
def test_missing_api_key_fails_before_any_request(key):
    provider, transport = make_provider((200, response_body('{"title": "x", "count": 1}')))

    with override_settings(OPENAI_API_KEY=key):
        with pytest.raises(ModelConfigError) as info:
            call(provider)

    assert "OPENAI_API_KEY" in info.value.message
    assert transport.requests == []


def test_changed_api_key_is_picked_up():
    provider, transport = make_provider(
        (200, response_body('{"title": "x", "count": 1}')),
        (200, response_body('{"title": "x", "count": 1}')),
    )
    call(provider)

    with override_settings(OPENAI_API_KEY="sk-test-rotated-key"):
        call(provider)

    assert transport.requests[1].headers["authorization"] == "Bearer sk-test-rotated-key"
