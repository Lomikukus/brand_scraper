from __future__ import annotations

import pytest

from app.services.scraper import ScrapeFailure, _playwright_extract


@pytest.mark.integration
def test_playwright_smoke_example_dot_com():
    try:
        colors, fonts, button = _playwright_extract("https://example.com", timeout_ms=8000)
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"Playwright/browser not available in test env: {exc}")

    assert isinstance(colors, list)
    assert isinstance(fonts, list)
    assert button is None or isinstance(button, dict)


@pytest.mark.integration
def test_fallback_path_when_playwright_unavailable(monkeypatch):
    monkeypatch.setattr(
        "app.services.scraper._playwright_extract",
        lambda _url: (_ for _ in ()).throw(ScrapeFailure("playwright_error", "fail")),
    )
    monkeypatch.setattr(
        "app.services.scraper._requests_extract",
        lambda _url: (["#ABCDEF"], ["Arial"], None),
    )

    from app.services.scraper import scrape_styles

    result = scrape_styles("https://example.com")
    assert result["sourceMeta"]["engine"] == "requests_bs4"
