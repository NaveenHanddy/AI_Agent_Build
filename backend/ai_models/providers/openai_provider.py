"""OpenAI provider (Responses API). This module and openai_compatible.py are the only ones that
import the OpenAI SDK.

Error messages are fixed text: they never include the API key or the provider's
response body, which can echo the requirement text back.
"""
import logging
from typing import Optional

import openai
from django.conf import settings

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
from ai_models.providers.base import ModelProvider, parse_output
from ai_models.types import Usage

logger = logging.getLogger(__name__)


class OpenAIProvider(ModelProvider):
    name = "openai"

    def __init__(self, http_client=None) -> None:
        self._http_client = http_client  # Tests pass an httpx2 client with a mock transport.
        self._client: Optional[openai.OpenAI] = None
        self._client_key: Optional[str] = None

    def _get_client(self) -> openai.OpenAI:
        api_key = settings.OPENAI_API_KEY.strip()
        if not api_key:
            raise ModelConfigError("OPENAI_API_KEY is not set.")
        if self._client is None or self._client_key != api_key:
            # max_retries=0: ai_models.service owns retries, so every attempt is recorded.
            self._client = openai.OpenAI(api_key=api_key, max_retries=0, http_client=self._http_client)
            self._client_key = api_key
        return self._client

    def generate(self, messages, schema, model, timeout):
        client = self._get_client()
        try:
            response = client.responses.create(
                model=model,
                input=[{"role": m.role, "content": m.content} for m in messages],
                text={
                    "format": {
                        "type": "json_schema",
                        "name": schema.__name__,
                        "schema": schema.model_json_schema(),
                        "strict": False,
                    }
                },
                store=False,
                timeout=timeout,
            )
        except openai.APIError as exc:
            raise translate_error(exc, model, "OpenAI") from None

        usage = Usage(
            input_tokens=getattr(response.usage, "input_tokens", 0) or 0,
            output_tokens=getattr(response.usage, "output_tokens", 0) or 0,
        )
        if response.status == "incomplete":
            reason = getattr(response.incomplete_details, "reason", None) or "unknown"
            raise ModelOutputError(
                "The model response was incomplete.", [f"Response incomplete: {reason}"], usage
            )
        if response.status == "failed":
            raise ModelUnavailable("The model provider failed to complete the request.", usage)
        text = response.output_text
        if not text:
            raise ModelOutputError(
                "The model returned no text.", ["Empty response (the model may have refused)."], usage
            )
        return parse_output(text, schema, usage), usage


def _retry_after(exc: openai.APIStatusError) -> Optional[float]:
    for header, divisor in (("retry-after-ms", 1000), ("retry-after", 1)):
        value = exc.response.headers.get(header)
        if value is None:
            continue
        try:
            seconds = float(value) / divisor
        except ValueError:
            continue
        if 0 <= seconds < float("inf"):
            return seconds
    return None


def translate_error(exc: openai.APIError, model: str, label: str) -> ModelError:
    """Map an OpenAI SDK error (also raised for OpenAI-compatible platforms) to a ModelError.
    Messages are fixed text naming the platform; the response body is never included."""
    if isinstance(exc, openai.APITimeoutError):
        return ModelTimeout("The model did not respond in time.")
    if isinstance(exc, openai.APIConnectionError):
        return ModelUnavailable("Could not connect to the model provider.")
    if not isinstance(exc, openai.APIStatusError):
        return ModelUnavailable("The model provider returned an unexpected response.")

    status = exc.status_code
    logger.warning(
        "%s request failed: status=%s code=%s request_id=%s", label, status, exc.code, exc.request_id
    )
    if status == 429:
        if exc.code == "insufficient_quota":
            return ModelQuotaExceeded(f"The {label} account has no quota left. Check billing.")
        return ModelRateLimited(
            "The model provider is rate limiting requests.", retry_after=_retry_after(exc)
        )
    if status in (401, 403):
        return ModelConfigError(f"{label} rejected the API key or its permissions.")
    if status == 404:
        return ModelConfigError(f"Model '{model}' was not found or is not available to this account.")
    if status >= 500 or status == 408:
        return ModelUnavailable("The model provider is unavailable.")
    return ModelRequestError(f"The model provider rejected the request (HTTP {status}).")
