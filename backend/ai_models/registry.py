"""Provider name -> provider instance. The OpenAI provider is added in task 5.

The fake provider is not registered here: tests install it (tests/conftest.py), so it
can never serve a real deployment.
"""
from ai_models.errors import ModelConfigError
from ai_models.providers.base import ModelProvider

PROVIDERS: dict[str, ModelProvider] = {}


def get_provider(name: str) -> ModelProvider:
    try:
        return PROVIDERS[name]
    except KeyError:
        raise ModelConfigError(f"Model provider '{name}' is not available.") from None
