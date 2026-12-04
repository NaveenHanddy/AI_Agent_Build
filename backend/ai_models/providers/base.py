import json
from abc import ABC, abstractmethod
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from ai_models.errors import ModelOutputError
from ai_models.types import Message, Usage

T = TypeVar("T", bound=BaseModel)


class ModelProvider(ABC):
    """A model provider (docs/ARCHITECTURE.md). Agents never call this directly: use ai_models.service."""

    name: str

    @abstractmethod
    def generate(
        self, messages: list[Message], schema: type[T], model: str, timeout: float
    ) -> tuple[T, Usage]:
        """Return the output validated against `schema`, and the tokens used.

        Raise a subclass of ai_models.errors.ModelError on failure.
        """


def parse_output(text: str, schema: type[T], usage: Usage) -> T:
    """Parse the model's JSON text and validate it against the schema."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError) as exc:
        raise ModelOutputError(
            "The model did not return valid JSON.", [f"Invalid JSON: {exc}"], usage
        ) from None
    try:
        return schema.model_validate(data)
    except ValidationError as exc:
        errors = [
            f"{'.'.join(str(part) for part in err['loc']) or '(root)'}: {err['msg']}"
            for err in exc.errors()
        ]
        raise ModelOutputError(
            "The model output does not match the expected schema.", errors, usage
        ) from None
