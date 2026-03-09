from __future__ import annotations

import pytest

from app.services.scraper import ScrapeFailure, _playwright_signals, scrape_styles


@pytest.mark.integration
def test_playwright_smoke_example_dot_com():
    try:
        result = _playwright_signals("https://example.com", timeout_ms=8000, headless=True)
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"Playwright/browser not available in test env: {exc}")

    assert isinstance(result.get("colors", []), list)
    assert isinstance(result.get("fonts", []), list)
    assert isinstance(result.get("buttons", []), list)


@pytest.mark.integration
def test_fallback_path_when_playwright_unavailable(monkeypatch):
    monkeypatch.setattr(
        "app.services.scraper._playwright_signals",
        lambda *args, **kwargs: (_ for _ in ()).throw(ScrapeFailure("playwright_error", "fail")),
    )
    monkeypatch.setattr(
        "app.services.scraper._extract_static_signals",
        lambda _url: {
            "engine": "requests_bs4",
            "colors": ["#ABCDEF"] * 20,
            "fonts": ["Arial"] * 5,
            "buttons": [{"background": "#ABCDEF", "area": 900}],
            "tokens": [{"name": "x", "value": "#ABCDEF"}],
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
    assert not result.get("needs_interaction")
    assert "requests_bs4" in result["engine_chain"]
