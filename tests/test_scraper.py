from __future__ import annotations

import pytest

from app.services.scraper import ScrapeFailure, scrape_styles



def test_scrape_styles_invalid_url_raises():
    with pytest.raises(ScrapeFailure) as exc:
        scrape_styles("not-a-url")
    assert exc.value.code == "invalid_url"



def test_scrape_styles_fallback_to_default(monkeypatch):
    def fail_playwright(_):
        raise ScrapeFailure("blocked", "blocked")

    def fail_requests(_):
        raise ScrapeFailure("http_error", "http")

    monkeypatch.setattr("app.services.scraper._playwright_extract", fail_playwright)
    monkeypatch.setattr("app.services.scraper._requests_extract", fail_requests)

    result = scrape_styles("https://example.com")
    assert result["sourceMeta"]["engine"] == "default"
    assert result["palette"]["primary"].startswith("#")
    assert result["sourceMeta"]["warnings"]



def test_scrape_styles_uses_playwright_when_available(monkeypatch):
    monkeypatch.setattr(
        "app.services.scraper._playwright_extract",
        lambda _: (["#112233", "#445566"], ["Helvetica, Arial"], {"background": "#112233"}),
    )

    result = scrape_styles("https://example.com")
    assert result["sourceMeta"]["engine"] == "playwright"
    assert result["palette"]["primary"] == "#112233"
    assert result["typography"]["bodyFont"] == "Helvetica"
