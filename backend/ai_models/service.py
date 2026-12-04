"""The single entry point for model calls. Agents call generate(); nothing else calls providers."""
import time
from dataclasses import dataclass
from typing import Generic, Optional, TypeVar

from django.conf import settings
from pydantic import BaseModel

from ai_models.errors import ModelConfigError, ModelError
from ai_models.models import AIModelConfig, AIModelUsage
from ai_models.registry import get_provider
from ai_models.types import Message, Usage

T = TypeVar("T", bound=BaseModel)


@dataclass
class ModelResult(Generic[T]):
    output: T
    usage: AIModelUsage


def get_active_config(purpose: str) -> AIModelConfig:
    config = AIModelConfig.objects.filter(purpose=purpose, active=True).first()
    if config is None:
        raise ModelConfigError(
            f"No active model is configured for '{purpose}'. "
            "Run: python backend/manage.py seed_model_config"
        )
    return config


def generate(
    *,
    purpose: str,
    messages: list[Message],
    schema: type[T],
    execution,
    timeout: Optional[float] = None,
) -> ModelResult[T]:
    """Call the model configured for `purpose` and validate its output against `schema`.

    Every call that reaches a provider is recorded in ai_model_usage, including failures.
    Raises a subclass of ai_models.errors.ModelError on failure.
    """
    config = get_active_config(purpose)
    provider = get_provider(config.provider)
    timeout = timeout if timeout is not None else settings.AI_MODEL_TIMEOUT_SECONDS

    usage = Usage()
    status, error_code = AIModelUsage.Status.ERROR, "unexpected_error"
    started = time.monotonic()
    try:
        output, usage = provider.generate(messages, schema, config.model, timeout)
        status, error_code = AIModelUsage.Status.SUCCESS, ""
    except ModelError as exc:
        usage = exc.usage or Usage()
        error_code = exc.code
        raise
    finally:
        record = AIModelUsage.objects.create(
            execution=execution,
            provider=config.provider,
            model=config.model,
            purpose=purpose,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            duration_ms=max(0, round((time.monotonic() - started) * 1000)),
            status=status,
            error_code=error_code,
        )
    return ModelResult(output=output, usage=record)
