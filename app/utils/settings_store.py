from __future__ import annotations

import os
from pathlib import Path
import sys
from typing import Any

SETTINGS_DEFAULTS = {
    "ai_provider": "off",
    "cloud_api_key": "",
    "cloud_base_url": "https://openrouter.ai/api/v1",
    "cloud_model": "openai/gpt-4.1-mini",
    "ollama_base_url": "http://127.0.0.1:11434",
    "ollama_model": "llama3.1",
}

KEY_TO_ENV = {
    "ai_provider": "AI_PROVIDER",
    "cloud_api_key": "AI_CLOUD_API_KEY",
    "cloud_base_url": "AI_CLOUD_BASE_URL",
    "cloud_model": "AI_CLOUD_MODEL",
    "ollama_base_url": "AI_OLLAMA_BASE_URL",
    "ollama_model": "AI_OLLAMA_MODEL",
}



def _env_file_path() -> Path:
    if getattr(sys, "frozen", False):
        config_dir = Path.home() / ".ai_email_builder"
        config_dir.mkdir(parents=True, exist_ok=True)
        return config_dir / ".env"
    return Path(__file__).resolve().parents[2] / ".env"



def _parse_env_text(text: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        result[key] = value
    return result



def load_env_file() -> dict[str, str]:
    path = _env_file_path()
    if not path.exists():
        return {}
    values = _parse_env_text(path.read_text(encoding="utf-8"))
    for key, value in values.items():
        os.environ[key] = value
    return values



def get_settings() -> dict[str, str]:
    load_env_file()
    out: dict[str, str] = {}
    for field, env_key in KEY_TO_ENV.items():
        out[field] = os.getenv(env_key, SETTINGS_DEFAULTS[field])
    return out



def save_settings(payload: dict[str, Any]) -> dict[str, str]:
    current = get_settings()
    updated = dict(current)

    for field in KEY_TO_ENV:
        if field in payload and isinstance(payload[field], str):
            updated[field] = payload[field].strip()

    provider = updated.get("ai_provider", "off").lower()
    if provider not in {"cloud", "ollama", "off"}:
        updated["ai_provider"] = "off"

    env_lines = []
    for field, env_key in KEY_TO_ENV.items():
        value = updated.get(field, "")
        os.environ[env_key] = value
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        env_lines.append(f'{env_key}="{escaped}"')

    path = _env_file_path()
    path.write_text("\n".join(env_lines) + "\n", encoding="utf-8")
    return updated
