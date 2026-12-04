"""Errors raised by the model interface. Messages are safe to show to users."""
from typing import Optional

from ai_models.types import Usage


class ModelError(Exception):
    code = "model_error"
    temporary = False  # True: a retry may succeed (task 5 retries these).

    def __init__(self, message: str, usage: Optional[Usage] = None) -> None:
        super().__init__(message)
        self.message = message
        self.usage = usage  # Tokens spent before the failure, if the provider reported any.


class ModelTimeout(ModelError):
    code = "timeout"
    temporary = True


class ModelRateLimited(ModelError):
    code = "rate_limited"
    temporary = True


class ModelUnavailable(ModelError):
    code = "unavailable"
    temporary = True


class ModelOutputError(ModelError):
    """The model answered, but not with JSON that matches the schema."""

    code = "invalid_output"

    def __init__(self, message: str, errors: list[str], usage: Optional[Usage] = None) -> None:
        super().__init__(message, usage)
        self.errors = errors  # Readable problems, to send back to the model on a retry.


class ModelConfigError(ModelError):
    code = "config_error"
