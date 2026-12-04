"""Fake provider for tests. Never calls a network service."""
import json
from dataclasses import dataclass, field
from typing import Any, Optional

from ai_models.errors import ModelError, ModelRateLimited, ModelTimeout, ModelUnavailable
from ai_models.providers.base import ModelProvider, parse_output
from ai_models.types import Message, Usage


@dataclass
class FakeCall:
    messages: list[Message]
    schema: type
    model: str
    timeout: float


@dataclass
class _Scripted:
    text: Optional[str] = None
    error: Optional[ModelError] = None
    usage: Usage = field(default_factory=Usage)


class FakeProvider(ModelProvider):
    """Returns scripted responses in order and records every call in `calls`."""

    name = "fake"

    def __init__(self) -> None:
        self.calls: list[FakeCall] = []
        self._queue: list[_Scripted] = []

    # Scripting ---------------------------------------------------------------------

    def add_json(self, data: Any, input_tokens: int = 100, output_tokens: int = 50) -> "FakeProvider":
        return self.add_text(json.dumps(data), input_tokens, output_tokens)

    def add_text(self, text: str, input_tokens: int = 100, output_tokens: int = 50) -> "FakeProvider":
        self._queue.append(_Scripted(text=text, usage=Usage(input_tokens, output_tokens)))
        return self

    def add_error(self, error: ModelError) -> "FakeProvider":
        self._queue.append(_Scripted(error=error))
        return self

    def add_timeout(self) -> "FakeProvider":
        return self.add_error(ModelTimeout("The model did not respond in time."))

    def add_rate_limit(self) -> "FakeProvider":
        return self.add_error(ModelRateLimited("The model provider is rate limiting requests."))

    def add_unavailable(self) -> "FakeProvider":
        return self.add_error(ModelUnavailable("The model provider is unavailable."))

    # Provider ----------------------------------------------------------------------

    def generate(self, messages, schema, model, timeout):
        self.calls.append(FakeCall(list(messages), schema, model, timeout))
        if not self._queue:
            raise AssertionError("FakeProvider has no scripted response left.")
        scripted = self._queue.pop(0)
        if scripted.error is not None:
            raise scripted.error
        return parse_output(scripted.text, schema, scripted.usage), scripted.usage
