from __future__ import annotations

import pytest

from app.services.scraper import ScrapeFailure, scrape_styles



def test_scrape_styles_invalid_url_raises():
    with pytest.raises(ScrapeFailure) as exc:
        scrape_styles("not-a-url")
    assert exc.value.code == "invalid_url"



def test_scrape_styles_returns_default_if_everything_fails(monkeypatch):
    monkeypatch.setattr(
        "app.services.scraper._playwright_signals",
        lambda *args, **kwargs: (_ for _ in ()).throw(ScrapeFailure("blocked", "blocked")),
    )
    monkeypatch.setattr(
        "app.services.scraper._extract_static_signals",
        lambda *args, **kwargs: (_ for _ in ()).throw(ScrapeFailure("http_error", "http")),
    )
    monkeypatch.setattr(
        "app.services.scraper.start_scrape_session",
        lambda _url: (_ for _ in ()).throw(ScrapeFailure("browser_missing", "missing")),
    )

    result = scrape_styles("https://example.com")
    assert result["theme"]["palette"]["primary"].startswith("#")
    assert result["warnings"]



def test_scrape_styles_direct_result_when_quality_good(monkeypatch):
    monkeypatch.setattr(
        "app.services.scraper._playwright_signals",
        lambda *args, **kwargs: {
            "engine": "playwright",
            "colors": ["#112233"] * 40,
            "fonts": ["Helvetica, Arial"] * 10,
            "buttons": [{"background": "#112233", "area": 1200}],
            "tokens": [{"name": "brand-primary", "value": "#112233"}],
            "meta_colors": [],
            "favicon": None,
        },
    )
    monkeypatch.setattr(
        "app.services.scraper._extract_static_signals",
        lambda *args, **kwargs: {
            "engine": "requests_bs4",
            "colors": ["#EEEEEE"] * 20,
            "fonts": ["Arial"] * 5,
            "buttons": [],
            "tokens": [],
            "meta_colors": [],
            "favicon": None,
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

    result = scrape_styles("https://example.com")
    assert "needs_interaction" not in result
    assert "confidence" in result
    assert "evidence" in result
    assert "playwright" in result["engine_chain"]



def test_scrape_styles_starts_headed_session_when_quality_low(monkeypatch):
    monkeypatch.setattr(
        "app.services.scraper._playwright_signals",
        lambda *args, **kwargs: {
            "engine": "playwright",
            "colors": ["#112233"],
            "fonts": ["Arial"],
            "buttons": [],
            "tokens": [],
            "meta_colors": [],
            "favicon": None,
        },
    )
    monkeypatch.setattr(
        "app.services.scraper._extract_static_signals",
        lambda *args, **kwargs: {
            "engine": "requests_bs4",
            "colors": ["#EEEEEE"],
            "fonts": [],
            "buttons": [],
            "tokens": [],
            "meta_colors": [],
            "favicon": None,
        },
    )
    monkeypatch.setattr(
        "app.services.scraper.start_scrape_session",
        lambda _url: {"session_id": "abc123", "mode": "headed_external_chromium", "instructions": "test"},
    )

    result = scrape_styles("https://example.com")
    assert result["needs_interaction"] is True
    assert result["session_id"] == "abc123"



def test_scrape_styles_applies_ai_refinement(monkeypatch):
    monkeypatch.setattr(
        "app.services.scraper._playwright_signals",
        lambda *args, **kwargs: {
            "engine": "playwright",
            "colors": ["#222222"] * 30,
            "fonts": ["Arial"] * 5,
            "buttons": [{"background": "#222222", "area": 500}],
            "tokens": [{"name": "primary", "value": "#222222"}],
            "meta_colors": [],
            "favicon": None,
        },
    )
    monkeypatch.setattr(
        "app.services.scraper._extract_static_signals",
        lambda *args, **kwargs: {
            "engine": "requests_bs4",
            "colors": ["#0A84FF"] * 10,
            "fonts": ["Arial"],
            "buttons": [],
            "tokens": [],
            "meta_colors": [],
            "favicon": None,
        },
    )

    def fake_refine(_raw, base):
        updated = dict(base)
        updated["palette"] = dict(base["palette"])
        updated["palette"]["primary"] = "#FF0000"
        return {
            "theme": updated,
            "confidence_delta": 0.2,
            "provider": "ollama",
            "warnings": [],
            "explanations": ["Adjusted primary for stronger brand contrast."],
            "alternatives": [],
        }

    monkeypatch.setattr("app.services.scraper.refine_theme_with_ai", fake_refine)
    result = scrape_styles("https://example.com")

    assert result["theme"]["palette"]["primary"] == "#FF0000"
    assert "ai_refiner" in result["engine_chain"]
    assert result["meta"]["provider"] == "ollama"
