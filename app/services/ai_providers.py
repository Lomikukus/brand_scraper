from __future__ import annotations

import json
import os
from typing import Any

import requests


class AIProviderError(Exception):
    pass


class BaseAIProvider:
    name = "base"

    def available(self) -> bool:
        return True

    def refine_theme(self, raw_signals: dict[str, Any], base_theme: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def prompt_edit_email(self, context: dict[str, Any], user_prompt: str) -> dict[str, Any]:
        raise NotImplementedError


class CloudAIProvider(BaseAIProvider):
    name = "cloud"

    def __init__(self) -> None:
        self.api_key = os.getenv("AI_CLOUD_API_KEY", "")
        self.base_url = os.getenv("AI_CLOUD_BASE_URL", "https://openrouter.ai/api/v1")
        self.model = os.getenv("AI_CLOUD_MODEL", "openai/gpt-4.1-mini")

    def available(self) -> bool:
        return bool(self.api_key)

    def _chat_json(self, system_prompt: str, user_payload: dict[str, Any]) -> dict[str, Any]:
        if not self.available():
            raise AIProviderError("Cloud provider missing AI_CLOUD_API_KEY.")

        url = self.base_url.rstrip("/") + "/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        if "openrouter.ai" in self.base_url:
            headers["HTTP-Referer"] = os.getenv("AI_APP_SITE_URL", "https://localhost")
            headers["X-Title"] = os.getenv("AI_APP_TITLE", "AI Email Builder")
        payload = {
            "model": self.model,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(user_payload)},
            ],
            "temperature": 0.2,
        }

        try:
            response = requests.post(url, headers=headers, json=payload, timeout=30)
        except requests.RequestException as exc:
            raise AIProviderError(f"Cloud provider request failed: {exc}") from exc

        if response.status_code >= 400:
            raise AIProviderError(f"Cloud provider returned HTTP {response.status_code}")

        try:
            body = response.json()
            content = body["choices"][0]["message"]["content"]
            return json.loads(content)
        except Exception as exc:
            raise AIProviderError("Cloud provider returned invalid JSON payload.") from exc

    def refine_theme(self, raw_signals: dict[str, Any], base_theme: dict[str, Any]) -> dict[str, Any]:
        system_prompt = (
            "You are a strict JSON theme refiner. Return JSON only with keys: "
            "theme, confidence_delta, explanations, alternatives. "
            "Never include scripts or URLs. Keep CSS-safe values only."
        )
        return self._chat_json(system_prompt, {"raw_signals": raw_signals, "base_theme": base_theme})

    def prompt_edit_email(self, context: dict[str, Any], user_prompt: str) -> dict[str, Any]:
        system_prompt = (
            "You are a strict JSON email editor. Return JSON only with keys: "
            "operations, preview_html, preview_css, notes. "
            "operations is an array of structured edits."
        )
        payload = {"context": context, "prompt": user_prompt}
        return self._chat_json(system_prompt, payload)


class OllamaAIProvider(BaseAIProvider):
    name = "ollama"

    def __init__(self) -> None:
        self.base_url = os.getenv("AI_OLLAMA_BASE_URL", "http://127.0.0.1:11434")
        self.model = os.getenv("AI_OLLAMA_MODEL", "llama3.1")

    def _generate_json(self, instruction: str, payload: dict[str, Any]) -> dict[str, Any]:
        url = self.base_url.rstrip("/") + "/api/generate"
        prompt = instruction + "\n\nJSON input:\n" + json.dumps(payload)

        request_payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.2},
        }

        try:
            response = requests.post(url, json=request_payload, timeout=30)
        except requests.RequestException as exc:
            raise AIProviderError(f"Ollama request failed: {exc}") from exc

        if response.status_code >= 400:
            raise AIProviderError(f"Ollama returned HTTP {response.status_code}")

        try:
            data = response.json()
            text = data.get("response", "{}")
            return json.loads(text)
        except Exception as exc:
            raise AIProviderError("Ollama returned invalid JSON payload.") from exc

    def refine_theme(self, raw_signals: dict[str, Any], base_theme: dict[str, Any]) -> dict[str, Any]:
        instruction = (
            "Return valid JSON with keys: theme, confidence_delta, explanations, alternatives. "
            "No markdown, no prose outside JSON, CSS-safe values only."
        )
        return self._generate_json(instruction, {"raw_signals": raw_signals, "base_theme": base_theme})

    def prompt_edit_email(self, context: dict[str, Any], user_prompt: str) -> dict[str, Any]:
        instruction = (
            "Return valid JSON with keys: operations, preview_html, preview_css, notes. "
            "Use structured operations and preserve brand theme."
        )
        return self._generate_json(instruction, {"context": context, "prompt": user_prompt})


class OffAIProvider(BaseAIProvider):
    name = "off"

    def available(self) -> bool:
        return False

    def refine_theme(self, raw_signals: dict[str, Any], base_theme: dict[str, Any]) -> dict[str, Any]:
        raise AIProviderError("AI provider is disabled.")

    def prompt_edit_email(self, context: dict[str, Any], user_prompt: str) -> dict[str, Any]:
        raise AIProviderError("AI provider is disabled.")
