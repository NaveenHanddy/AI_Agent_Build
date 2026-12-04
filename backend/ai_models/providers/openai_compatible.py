"""Providers for platforms with an OpenAI-compatible Chat Completions API: Google Gemini, Groq,
and any platform listed in AI_PROVIDERS (docs/SETUP.md). Uses the OpenAI SDK with the
platform's base URL and key; no other SDK is needed.

Platforms differ in how well they follow a JSON schema, so ai_models.service validates every
reply and the agents retry once with the problems. `json_mode`:
- json_schema: send the schema as response_format (non-strict).
- json_object: ask for plain JSON and put the schema in the prompt, for models that reject schemas.
"""
import json
from typing import Optional

import openai
from django.conf import settings

from ai_models.errors import ModelConfigError, ModelOutputError
from ai_models.providers.base import ModelProvider, parse_output
from ai_models.providers.openai_provider import translate_error
from ai_models.types import Usage

SCHEMA_INSTRUCTION = (
    "Reply with a single JSON object only, with no other text, that matches this JSON schema:\n{schema}"
)


class OpenAICompatibleProvider(ModelProvider):
    def __init__(self, name: str, http_client=None) -> None:
        self.name = name
        self._http_client = http_client  # Tests pass an httpx2 client with a mock transport.
        self._client: Optional[openai.OpenAI] = None
        self._client_args: Optional[tuple] = None

    def _config(self) -> dict:
        config = settings.MODEL_PROVIDERS.get(self.name)
        if config is None or config["kind"] != "openai_compatible":
            raise ModelConfigError(f"Model provider '{self.name}' is not configured.")
        return config

    def _get_client(self, config: dict) -> openai.OpenAI:
        api_key = (config.get("api_key") or "").strip()
        if not api_key:
            raise ModelConfigError(f"Set {config['key_setting']} in .env to use provider '{self.name}'.")
        args = (api_key, config["base_url"])
        if self._client is None or self._client_args != args:
            # max_retries=0: ai_models.service owns retries, so every attempt is recorded.
            self._client = openai.OpenAI(
                api_key=api_key, base_url=config["base_url"], max_retries=0, http_client=self._http_client
            )
            self._client_args = args
        return self._client

    def generate(self, messages, schema, model, timeout):
        config = self._config()
        client = self._get_client(config)
        payload = [{"role": m.role, "content": m.content} for m in messages]
        json_schema = schema.model_json_schema()
        if config["json_mode"] == "json_schema":
            response_format = {
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "schema": json_schema, "strict": False},
            }
        else:
            response_format = {"type": "json_object"}
            instruction = SCHEMA_INSTRUCTION.format(schema=json.dumps(json_schema))
            payload.insert(0, {"role": "system", "content": instruction})
        try:
            response = client.chat.completions.create(
                model=model,
                messages=payload,
                response_format=response_format,
                max_tokens=settings.AI_MODEL_MAX_OUTPUT_TOKENS,
                timeout=timeout,
            )
        except openai.APIError as exc:
            raise translate_error(exc, model, config["label"]) from None

        usage = Usage(
            input_tokens=getattr(response.usage, "prompt_tokens", 0) or 0,
            output_tokens=getattr(response.usage, "completion_tokens", 0) or 0,
        )
        if not response.choices:
            raise ModelOutputError("The model returned no answer.", ["Empty response."], usage)
        choice = response.choices[0]
        if choice.finish_reason == "length":
            raise ModelOutputError(
                "The model response was incomplete.", ["Response incomplete: max_output_tokens"], usage
            )
        text = choice.message.content
        if not text:
            reason = "the model refused" if choice.message.refusal else "no text"
            raise ModelOutputError("The model returned no text.", [f"Empty response ({reason})."], usage)
        return parse_output(text, schema, usage), usage
