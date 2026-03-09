from __future__ import annotations

from pathlib import Path

from app.api import create_app



def _make_dist(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    dist.mkdir(parents=True, exist_ok=True)
    (dist / "index.html").write_text("<html><body>ok</body></html>", encoding="utf-8")
    (dist / "app.js").write_text("console.log('ok')", encoding="utf-8")
    return dist



def test_health_and_index(tmp_path):
    app = create_app(_make_dist(tmp_path))
    client = app.test_client()

    health = client.get("/health")
    assert health.status_code == 200
    assert health.get_json() == {"status": "ok"}

    index = client.get("/")
    assert index.status_code == 200
    assert b"ok" in index.data



def test_export_endpoint(tmp_path):
    app = create_app(_make_dist(tmp_path))
    client = app.test_client()

    res = client.post(
        "/api/export-email",
        json={"html": "<p class='a'>Hi</p>", "css": ".a{color:red;}"},
    )
    assert res.status_code == 200
    data = res.get_json()
    assert "inlined_html" in data
    assert data["filename"].endswith(".html")



def test_export_save_endpoint(tmp_path, monkeypatch):
    app = create_app(_make_dist(tmp_path))
    client = app.test_client()

    monkeypatch.setattr("app.api.save_export_to_downloads", lambda _html, _css: {"saved": "true", "path": "/tmp/x.html"})

    res = client.post(
        "/api/export-email-save",
        json={"html": "<p class='a'>Hi</p>", "css": ".a{color:red;}"},
    )
    assert res.status_code == 200
    data = res.get_json()
    assert data["saved"] == "true"
    assert data["path"].endswith(".html")



def test_refine_theme_endpoint(tmp_path, monkeypatch):
    app = create_app(_make_dist(tmp_path))
    client = app.test_client()

    monkeypatch.setattr(
        "app.api.refine_theme_with_ai",
        lambda raw, base: {"theme": base, "confidence_delta": 0.1, "provider": "off", "warnings": []},
    )

    res = client.post("/api/refine-theme", json={"raw_signals": {"colors": []}, "base_theme": {"palette": {}}})
    assert res.status_code == 200
    data = res.get_json()
    assert "provider" in data



def test_prompt_edit_endpoint(tmp_path, monkeypatch):
    app = create_app(_make_dist(tmp_path))
    client = app.test_client()

    monkeypatch.setattr(
        "app.api.prompt_edit_email_with_ai",
        lambda context, user_prompt: {
            "operations": [{"type": "replace_text"}],
            "preview_html": context["html"],
            "preview_css": context["css"],
            "provider": "off",
            "warnings": [],
        },
    )

    res = client.post(
        "/api/prompt-edit-email",
        json={"html": "<p>Hi</p>", "css": ".x{}", "theme": {}, "prompt": "shorter"},
    )
    assert res.status_code == 200
    data = res.get_json()
    assert "operations" in data



def test_settings_endpoints(tmp_path, monkeypatch):
    app = create_app(_make_dist(tmp_path))
    client = app.test_client()

    monkeypatch.setattr(
        "app.api.get_settings",
        lambda: {
            "ai_provider": "off",
            "cloud_api_key": "",
            "cloud_base_url": "https://openrouter.ai/api/v1",
            "cloud_model": "openai/gpt-4.1-mini",
            "ollama_base_url": "http://127.0.0.1:11434",
            "ollama_model": "llama3.1",
        },
    )
    monkeypatch.setattr(
        "app.api.save_settings",
        lambda payload: {**payload, "cloud_base_url": "https://openrouter.ai/api/v1"},
    )

    res_get = client.get("/api/settings")
    assert res_get.status_code == 200
    assert "ai_provider" in res_get.get_json()

    res_post = client.post("/api/settings", json={"ai_provider": "cloud", "cloud_api_key": "sk-or-abc"})
    assert res_post.status_code == 200
    assert res_post.get_json()["ai_provider"] == "cloud"



def test_scrape_endpoint_mocked_direct(tmp_path, monkeypatch):
    app = create_app(_make_dist(tmp_path))
    client = app.test_client()

    monkeypatch.setattr(
        "app.api.scrape_styles",
        lambda _url: {
            "theme": {
                "palette": {"all": ["#000000"], "primary": "#000000", "secondary": "#111111", "accent": "#222222"},
                "typography": {"all": ["Arial"]},
                "buttonPrimary": {"background": "#000000"},
                "buttonSecondary": {"background": "#ffffff"},
            },
            "meta": {"provider": "off"},
            "warnings": [],
            "confidence": 0.8,
            "evidence": {"colors": ["#000000"], "fonts": ["Arial"], "buttons": [], "tokens": []},
            "engine_chain": ["requests_bs4"],
            "raw_signals": {"colors": ["#000000"]},
        },
    )

    res = client.post("/api/scrape-styles", json={"url": "https://example.com"})
    assert res.status_code == 200
    data = res.get_json()
    assert data["colors"] == ["#000000"]
    assert "confidence" in data



def test_scrape_endpoint_needs_interaction(tmp_path, monkeypatch):
    app = create_app(_make_dist(tmp_path))
    client = app.test_client()

    monkeypatch.setattr(
        "app.api.scrape_styles",
        lambda _url: {
            "needs_interaction": True,
            "session_id": "sess-1",
            "mode": "headed_external_chromium",
            "reason": "low_confidence",
            "next_action": "Complete headed capture",
            "instructions": "Browser open",
            "warnings": [],
        },
    )

    res = client.post("/api/scrape-styles", json={"url": "https://example.com"})
    assert res.status_code == 200
    assert res.get_json()["needs_interaction"] is True



def test_scrape_session_endpoints(tmp_path, monkeypatch):
    app = create_app(_make_dist(tmp_path))
    client = app.test_client()

    monkeypatch.setattr("app.api.start_scrape_session", lambda url: {"session_id": "s1", "mode": "headed_external_chromium", "instructions": "x"})
    monkeypatch.setattr(
        "app.api.capture_scrape_session",
        lambda sid: {
            "theme": {
                "palette": {"all": ["#000000"], "primary": "#000000", "secondary": "#111111", "accent": "#222222"},
                "typography": {"all": ["Arial"]},
                "buttonPrimary": {"background": "#000000"},
                "buttonSecondary": {"background": "#ffffff"},
            },
            "meta": {"provider": "off"},
            "warnings": [],
            "confidence": 0.9,
            "evidence": {"colors": ["#000000"], "fonts": ["Arial"], "buttons": [], "tokens": []},
            "engine_chain": ["playwright_headed"],
            "raw_signals": {"colors": ["#000000"]},
        },
    )
    monkeypatch.setattr("app.api.cancel_scrape_session", lambda sid: True)

    res_start = client.post("/api/scrape-session/start", json={"url": "https://example.com"})
    assert res_start.status_code == 200
    assert res_start.get_json()["session_id"] == "s1"

    res_capture = client.post("/api/scrape-session/capture", json={"session_id": "s1"})
    assert res_capture.status_code == 200
    assert "theme" in res_capture.get_json()

    res_cancel = client.post("/api/scrape-session/cancel", json={"session_id": "s1"})
    assert res_cancel.status_code == 200
    assert res_cancel.get_json()["cancelled"] is True
