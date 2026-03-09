from __future__ import annotations

import os
from pathlib import Path

from app.utils import settings_store



def test_save_and_get_settings(monkeypatch, tmp_path):
    env_path = tmp_path / ".env"
    monkeypatch.setattr(settings_store, "_env_file_path", lambda: env_path)

    saved = settings_store.save_settings(
        {
            "ai_provider": "cloud",
            "cloud_api_key": "sk-or-123",
            "cloud_base_url": "https://openrouter.ai/api/v1",
            "cloud_model": "openai/gpt-4.1-mini",
        }
    )

    assert saved["ai_provider"] == "cloud"
    assert env_path.exists()

    loaded = settings_store.get_settings()
    assert loaded["cloud_api_key"] == "sk-or-123"
    assert os.environ["AI_CLOUD_API_KEY"] == "sk-or-123"



def test_invalid_provider_falls_back_to_off(monkeypatch, tmp_path):
    env_path = tmp_path / ".env"
    monkeypatch.setattr(settings_store, "_env_file_path", lambda: env_path)

    saved = settings_store.save_settings({"ai_provider": "weird-provider"})
    assert saved["ai_provider"] == "off"
