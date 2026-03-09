from __future__ import annotations

import os
from typing import Any, Callable

from app.services.ai_providers import (
    AIProviderError,
    BaseAIProvider,
    CloudAIProvider,
    OffAIProvider,
    OllamaAIProvider,
)


Operation = Callable[[BaseAIProvider], dict[str, Any]]



def _provider_chain() -> list[BaseAIProvider]:
    configured = os.getenv("AI_PROVIDER", "off").strip().lower()
    cloud = CloudAIProvider()
    ollama = OllamaAIProvider()
    off = OffAIProvider()

    if configured == "cloud":
        return [cloud, ollama, off]
    if configured == "ollama":
        return [ollama, cloud, off]
    if configured == "off":
        return [off]
    return [cloud, ollama, off]



def run_provider_fallback(operation: Operation) -> tuple[dict[str, Any] | None, list[str], str]:
    warnings: list[str] = []

    for provider in _provider_chain():
        if not provider.available() and provider.name != "off":
            warnings.append(f"Provider {provider.name} unavailable in environment.")
            continue

        if provider.name == "off":
            return None, warnings, "off"

        try:
            payload = operation(provider)
            return payload, warnings, provider.name
        except AIProviderError as exc:
            warnings.append(f"Provider {provider.name} failed: {exc}")
        except Exception as exc:
            warnings.append(f"Provider {provider.name} failed unexpectedly: {exc}")

    return None, warnings, "off"
