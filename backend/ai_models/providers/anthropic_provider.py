"""Anthropic (Claude) provider, using Anthropic's SDK and its structured outputs (a JSON schema in
`output_config`). The only module that imports the Anthropic SDK.

Error messages are fixed text: they never include the API key or the response body.
"""
import logging
from typing import Optional

import anthropic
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


class AnthropicProvider(ModelProvider):
    name = "anthropic"

    def __init__(self, http_client=None) -> None:
        self._http_client = http_client  # Tests pass an httpx2 client with a mock transport.
        self._client: Optional[anthropic.Anthropic] = None
        self._client_key: Optional[str] = None

    def _get_client(self) -> anthropic.Anthropic:
        config = settings.MODEL_PROVIDERS.get(self.name) or {}
        api_key = (config.get("api_key") or "").strip()
        if not api_key:
            raise ModelConfigError("Set ANTHROPIC_API_KEY in .env to use provider 'anthropic'.")
        if self._client is None or self._client_key != api_key:
            # max_retries=0: ai_models.service owns retries, so every attempt is recorded.
            self._client = anthropic.Anthropic(api_key=api_key, max_retries=0, http_client=self._http_client)
            self._client_key = api_key
        return self._client

    def generate(self, messages, schema, model, timeout):
        client = self._get_client()
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        conversation = [{"role": m.role, "content": m.content} for m in messages if m.role != "system"]
        try:
            response = client.messages.create(
                model=model,
                max_tokens=settings.AI_MODEL_MAX_OUTPUT_TOKENS,
                system=system,
                messages=conversation,
                # The SDK's transform adapts the Pydantic schema to the features the API supports.
                output_config={"format": {"type": "json_schema", "schema": anthropic.transform_schema(schema)}},
                timeout=timeout,
            )
        except anthropic.APIError as exc:
            raise _translate(exc, model) from None

        usage = Usage(
            input_tokens=getattr(response.usage, "input_tokens", 0) or 0,
            output_tokens=getattr(response.usage, "output_tokens", 0) or 0,
        )
        if response.stop_reason == "max_tokens":
            raise ModelOutputError(
                "The model response was incomplete.", ["Response incomplete: max_output_tokens"], usage
            )
        if response.stop_reason == "refusal":
            raise ModelOutputError("The model declined to answer.", ["Empty response (the model refused)."], usage)
        text = "".join(block.text for block in response.content if getattr(block, "type", "") == "text")
        if not text:
            raise ModelOutputError("The model returned no text.", ["Empty response."], usage)
        return parse_output(text, schema, usage), usage


def _retry_after(exc: anthropic.APIStatusError) -> Optional[float]:
    value = exc.response.headers.get("retry-after")
    try:
        seconds = float(value) if value is not None else None
    except ValueError:
        return None
    return seconds if seconds is not None and 0 <= seconds < float("inf") else None


def _translate(exc: anthropic.APIError, model: str) -> ModelError:
    if isinstance(exc, anthropic.APITimeoutError):
        return ModelTimeout("The model did not respond in time.")
    if isinstance(exc, anthropic.APIConnectionError):
        return ModelUnavailable("Could not connect to the model provider.")
    if not isinstance(exc, anthropic.APIStatusError):
        return ModelUnavailable("The model provider returned an unexpected response.")

    status = exc.status_code
    error_type = ""
    if isinstance(exc.body, dict):
        error_type = str((exc.body.get("error") or {}).get("type", ""))
    logger.warning(
        "Anthropic request failed: status=%s type=%s request_id=%s", status, error_type, exc.request_id
    )
    if status == 429:
        return ModelRateLimited("The model provider is rate limiting requests.", retry_after=_retry_after(exc))
    if status == 402 or error_type == "billing_error":
        return ModelQuotaExceeded("The Anthropic account has no credit left. Check billing.")
    if status in (401, 403):
        return ModelConfigError("Anthropic rejected the API key or its permissions.")
    if status == 404:
        return ModelConfigError(f"Model '{model}' was not found or is not available to this account.")
    if status >= 500 or status == 408:  # 529 means overloaded
        return ModelUnavailable("The model provider is unavailable.")
    return ModelRequestError(f"The model provider rejected the request (HTTP {status}).")
