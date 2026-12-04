"""Errors raised by the model interface. Messages are safe to show to users."""
from typing import Optional

from ai_models.types import Usage


class ModelError(Exception):
    code = "model_error"
    temporary = False  # True: a retry may succeed (task 5 retries these).

    def __init__(
        self, message: str, usage: Optional[Usage] = None, retry_after: Optional[float] = None
    ) -> None:
        super().__init__(message)
        self.message = message
        self.usage = usage  # Tokens spent before the failure, if the provider reported any.
        self.retry_after = retry_after  # Seconds the provider asked us to wait, if it said.


class ModelTimeout(ModelError):
    code = "timeout"
    temporary = True


class ModelRateLimited(ModelError):
    code = "rate_limited"
    temporary = True


class ModelUnavailable(ModelError):
    code = "unavailable"
    temporary = True


class ModelQuotaExceeded(ModelError):
    """The provider account has no quota or credit left. Retrying will not help."""

    code = "quota_exceeded"


class ModelRequestError(ModelError):
    """The provider rejected the request itself (for example a 400). Retrying will not help."""

    code = "request_rejected"


class ModelOutputError(ModelError):
    """The model answered, but not with JSON that matches the schema."""

    code = "invalid_output"

    def __init__(self, message: str, errors: list[str], usage: Optional[Usage] = None) -> None:
        super().__init__(message, usage)
        self.errors = errors  # Readable problems, to send back to the model on a retry.


class ModelConfigError(ModelError):
    code = "config_error"
