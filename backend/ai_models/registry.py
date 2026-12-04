"""Provider name -> provider instance, built from settings.MODEL_PROVIDERS (docs/SETUP.md).

Every configured provider is registered; one without a key fails with a clear message when it
is used. The fake provider is never registered here: tests install it (tests/conftest.py), so
it can never serve a real deployment.
"""
from django.conf import settings

from ai_models.errors import ModelConfigError
from ai_models.providers.base import ModelProvider


def default_providers() -> dict[str, ModelProvider]:
    from ai_models.providers.anthropic_provider import AnthropicProvider
    from ai_models.providers.openai_compatible import OpenAICompatibleProvider
    from ai_models.providers.openai_provider import OpenAIProvider

    providers: dict[str, ModelProvider] = {}
    for name, config in settings.MODEL_PROVIDERS.items():
        if config["kind"] == "openai":
            providers[name] = OpenAIProvider()
        elif config["kind"] == "anthropic":
            providers[name] = AnthropicProvider()
        else:
            providers[name] = OpenAICompatibleProvider(name)
    return providers


PROVIDERS: dict[str, ModelProvider] = default_providers()


def get_provider(name: str) -> ModelProvider:
    try:
        return PROVIDERS[name]
    except KeyError:
        known = ", ".join(sorted(PROVIDERS)) or "none"
        raise ModelConfigError(f"Model provider '{name}' is not available. Known providers: {known}.") from None
