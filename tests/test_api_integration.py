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

    assert client.get("/health").status_code == 200
    assert client.get("/").status_code == 200



def test_scrape_styles_starts_session(tmp_path, monkeypatch):
    app = create_app(_make_dist(tmp_path))
    client = app.test_client()

    monkeypatch.setattr(
        "app.api.scrape_styles",
        lambda _url: {
            "needs_interaction": True,
            "session_id": "s1",
            "mode": "headed_external_chromium",
            "instructions": "open",
        },
    )

    res = client.post("/api/scrape-styles", json={"url": "https://example.com"})
    assert res.status_code == 200
    assert res.get_json()["needs_interaction"] is True



def test_scrape_session_status_endpoint_with_result(tmp_path, monkeypatch):
    app = create_app(_make_dist(tmp_path))
    client = app.test_client()

    monkeypatch.setattr(
        "app.api.scrape_session_status",
        lambda _sid: {
            "state": "auto_captured",
            "result": {
                "theme": {
                    "palette": {"all": ["#000000"], "primary": "#000000", "secondary": "#111111", "accent": "#222222"},
                    "typography": {"all": ["Arial"]},
                    "buttonPrimary": {"background": "#000000"},
                    "buttonSecondary": {"background": "#ffffff"},
                },
                "meta": {"provider": "off"},
                "warnings": [],
                "confidence": 0.8,
                "evidence": {"colors": ["#000000"], "fonts": ["Arial"], "buttons": [], "tokens": [], "logos": []},
                "engine_chain": ["playwright_headed"],
                "raw_signals": {"colors": ["#000000"]},
                "interaction_completed": True,
                "logo_candidates": [],
                "selected_logo_url": None,
            },
        },
    )

    res = client.get("/api/scrape-session/status?session_id=s1")
    assert res.status_code == 200
    data = res.get_json()
    assert data["state"] == "auto_captured"
    assert "result" in data
    assert "theme" in data["result"]
    assert "logo_candidates" in data["result"]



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
            "evidence": {"colors": ["#000000"], "fonts": ["Arial"], "buttons": [], "tokens": [], "logos": []},
            "engine_chain": ["playwright_headed"],
            "raw_signals": {"colors": ["#000000"]},
            "interaction_completed": True,
            "logo_candidates": [],
            "selected_logo_url": None,
        },
    )
    monkeypatch.setattr("app.api.cancel_scrape_session", lambda sid: True)

    assert client.post("/api/scrape-session/start", json={"url": "https://example.com"}).status_code == 200
    assert client.post("/api/scrape-session/capture", json={"session_id": "s1"}).status_code == 200
    assert client.post("/api/scrape-session/cancel", json={"session_id": "s1"}).status_code == 200



def test_themes_endpoints(tmp_path, monkeypatch):
    app = create_app(_make_dist(tmp_path))
    client = app.test_client()

    monkeypatch.setattr("app.api.list_themes", lambda: [{"id": "t1", "name": "IBM"}])
    monkeypatch.setattr("app.api.save_theme", lambda name, theme, metadata: {"id": "t2", "name": name, "theme": theme, "metadata": metadata})
    monkeypatch.setattr("app.api.apply_theme", lambda _id: {"id": _id, "name": "IBM", "theme": {"palette": {}}})
    monkeypatch.setattr("app.api.rename_theme", lambda _id, _name: True)
    monkeypatch.setattr("app.api.delete_theme", lambda _id: True)

    assert client.get("/api/themes").status_code == 200
    assert client.post("/api/themes", json={"name": "IBM", "theme": {}}).status_code == 200
    assert client.post("/api/themes/apply", json={"id": "t1"}).status_code == 200
    assert client.post("/api/themes/rename", json={"id": "t1", "name": "IBM 2"}).status_code == 200
    assert client.post("/api/themes/delete", json={"id": "t1"}).status_code == 200



def test_settings_and_prompt_and_export_endpoints(tmp_path, monkeypatch):
    app = create_app(_make_dist(tmp_path))
    client = app.test_client()

    monkeypatch.setattr("app.api.get_settings", lambda: {"ai_provider": "off"})
    monkeypatch.setattr("app.api.save_settings", lambda payload: payload)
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
    monkeypatch.setattr("app.api.save_export_to_downloads", lambda _html, _css: {"saved": "true", "path": "/tmp/x.html"})

    assert client.get("/api/settings").status_code == 200
    assert client.post("/api/settings", json={"ai_provider": "cloud"}).status_code == 200
    assert client.post("/api/prompt-edit-email", json={"html": "<p>x</p>", "css": ".x{}", "theme": {}, "prompt": "shorter"}).status_code == 200
    assert client.post("/api/export-email-save", json={"html": "<p>x</p>", "css": ".x{}"}).status_code == 200
