from __future__ import annotations

import pytest

from app.services.scraper import ScrapeFailure, capture_scrape_session, scrape_session_status, scrape_styles



def test_scrape_styles_invalid_url_raises():
    with pytest.raises(ScrapeFailure) as exc:
        scrape_styles("not-a-url")
    assert exc.value.code == "invalid_url"



def test_scrape_styles_headed_first(monkeypatch):
    monkeypatch.setattr(
        "app.services.scraper.start_scrape_session",
        lambda _url: {
            "session_id": "sess-1",
            "mode": "headed_external_chromium",
            "instructions": "browser opened",
        },
    )

    result = scrape_styles("https://example.com")
    assert result["needs_interaction"] is True
    assert result["session_id"] == "sess-1"



def test_scrape_session_status_pending(monkeypatch):
    monkeypatch.setattr(
        "app.services.scraper.SESSION_MANAGER.status",
        lambda _sid: {"ok": True, "state": "loading", "instructions": "wait"},
    )
    monkeypatch.setattr("app.services.scraper.SESSION_MANAGER.consume_if_done", lambda _sid: None)

    status = scrape_session_status("sess-1")
    assert status["state"] == "loading"



def test_scrape_session_status_completed(monkeypatch):
    monkeypatch.setattr(
        "app.services.scraper.SESSION_MANAGER.status",
        lambda _sid: {"ok": True, "state": "auto_captured"},
    )
    monkeypatch.setattr(
        "app.services.scraper.SESSION_MANAGER.consume_if_done",
        lambda _sid: {
            "ok": True,
            "state": "auto_captured",
            "result": {
                "engine": "playwright_headed",
                "colors": ["#112233"] * 20,
                "fonts": ["Arial"] * 5,
                "buttons": [{"background": "#112233", "area": 500}],
                "tokens": [{"name": "brand", "value": "#112233"}],
                "meta_colors": [],
                "page_url": "https://example.com",
            },
        },
    )
    monkeypatch.setattr(
        "app.services.scraper.refine_theme_with_ai",
        lambda raw, base: {
            "theme": base,
            "confidence_delta": 0.0,
            "provider": "off",
            "warnings": [],
            "explanations": [],
            "alternatives": [],
        },
    )
    monkeypatch.setattr(
        "app.services.scraper._extract_static_signals",
        lambda _url: {
            "engine": "requests_bs4",
            "colors": ["#EEEEEE"],
            "fonts": ["Arial"],
            "buttons": [],
            "tokens": [],
            "meta_colors": [],
            "favicon": None,
        },
    )

    status = scrape_session_status("sess-1")
    assert status["state"] == "auto_captured"
    assert "result" in status
    assert "theme" in status["result"]



def test_capture_scrape_session(monkeypatch):
    monkeypatch.setattr(
        "app.services.scraper.SESSION_MANAGER.capture",
        lambda _sid: {"ok": True, "state": "captured", "result": {"colors": ["#abc"]}},
    )
    monkeypatch.setattr(
        "app.services.scraper.SESSION_MANAGER.consume_if_done",
        lambda _sid: {
            "ok": True,
            "state": "captured",
            "result": {
                "engine": "playwright_headed",
                "colors": ["#112233"] * 20,
                "fonts": ["Arial"] * 5,
                "buttons": [{"background": "#112233", "area": 500}],
                "tokens": [{"name": "brand", "value": "#112233"}],
                "meta_colors": [],
                "page_url": "https://example.com",
            },
        },
    )
    monkeypatch.setattr(
        "app.services.scraper.refine_theme_with_ai",
        lambda raw, base: {
            "theme": base,
            "confidence_delta": 0.0,
            "provider": "off",
            "warnings": [],
            "explanations": [],
            "alternatives": [],
        },
    )
    monkeypatch.setattr(
        "app.services.scraper._extract_static_signals",
        lambda _url: {
            "engine": "requests_bs4",
            "colors": ["#EEEEEE"],
            "fonts": ["Arial"],
            "buttons": [],
            "tokens": [],
            "meta_colors": [],
            "favicon": None,
        },
    )

    result = capture_scrape_session("sess-1")
    assert result["interaction_completed"] is True
    assert "theme" in result
