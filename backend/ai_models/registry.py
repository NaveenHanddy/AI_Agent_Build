"""Provider name -> provider instance.

The fake provider is never registered here: tests install it (tests/conftest.py), so it
can never serve a real deployment.
"""
from ai_models.errors import ModelConfigError
from ai_models.providers.base import ModelProvider


def default_providers() -> dict[str, ModelProvider]:
    from ai_models.providers.openai_provider import OpenAIProvider

    return {"openai": OpenAIProvider()}


PROVIDERS: dict[str, ModelProvider] = default_providers()


def get_provider(name: str) -> ModelProvider:
    try:
        return PROVIDERS[name]
    except KeyError:
        raise ModelConfigError(f"Model provider '{name}' is not available.") from None
