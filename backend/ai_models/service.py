"""The single entry point for model calls. Agents call generate(); nothing else calls providers."""
import logging
import random
import time
from dataclasses import dataclass
from typing import Generic, Optional, TypeVar

from django.conf import settings
from pydantic import BaseModel

from ai_models.errors import ModelConfigError, ModelError
from ai_models.models import AIModelConfig, AIModelUsage
from ai_models.registry import get_provider
from ai_models.types import Message, Usage

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

# Backoff between retries of temporary errors (docs/ARCHITECTURE.md).
RETRY_BASE_SECONDS = 1.0
RETRY_MAX_SECONDS = 20.0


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


def retry_delay(attempt: int, error: ModelError) -> float:
    """Seconds to wait before retry number `attempt` (1-based)."""
    if error.retry_after is not None:
        return min(max(error.retry_after, 0.0), RETRY_MAX_SECONDS)
    ceiling = min(RETRY_BASE_SECONDS * 2 ** (attempt - 1), RETRY_MAX_SECONDS)
    return ceiling * random.uniform(0.5, 1.0)


def generate(
    *,
    purpose: str,
    messages: list[Message],
    schema: type[T],
    execution=None,
    eval_run=None,
    timeout: Optional[float] = None,
    config: Optional[AIModelConfig] = None,
) -> ModelResult[T]:
    """Call the model configured for `purpose` and validate its output against `schema`.

    Temporary errors (timeout, rate limit, unavailable) are retried up to
    AI_MODEL_MAX_RETRIES times with backoff. Every attempt that reaches a provider is
    recorded in ai_model_usage, including failures. Raises a subclass of
    ai_models.errors.ModelError on failure.

    Usage is recorded against `execution` (an agent run) or `eval_run` (an evaluation run,
    docs/TESTING.md): exactly one must be given. `config` overrides the active configuration
    (evaluation runs use it to compare models without changing what real runs use).
    """
    if (execution is None) == (eval_run is None):
        raise ValueError("Pass exactly one of execution or eval_run.")
    config = config or get_active_config(purpose)
    provider = get_provider(config.provider)
    timeout = timeout if timeout is not None else settings.AI_MODEL_TIMEOUT_SECONDS
    max_retries = settings.AI_MODEL_MAX_RETRIES

    attempt = 0
    while True:
        try:
            return _call_once(config, provider, purpose, messages, schema, execution, eval_run, timeout)
        except ModelError as exc:
            if not exc.temporary or attempt >= max_retries:
                raise
            attempt += 1
            delay = retry_delay(attempt, exc)
            logger.warning(
                "Model call failed (%s); retry %d of %d in %.1fs",
                exc.code, attempt, max_retries, delay,
            )
            time.sleep(delay)


def _call_once(config, provider, purpose, messages, schema, execution, eval_run, timeout) -> ModelResult:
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
            eval_run=eval_run,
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
