from __future__ import annotations

import pytest
import requests
import types

from app.services.scraper import ScrapeFailure, _playwright_extract, _requests_extract, scrape_styles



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


def test_requests_extract_reads_linked_stylesheets(monkeypatch):
    class DummyResponse:
        def __init__(self, text: str, status_code: int = 200):
            self.text = text
            self.status_code = status_code

    html = '<html><head><link rel="stylesheet" href="/styles.css"></head><body></body></html>'
    css = "body{color:#123456;font-family:IBM Plex Sans, Arial;} .x{background:#abcdef;}"

    def fake_get(url, timeout, headers):
        if url == "https://example.com":
            return DummyResponse(html, 200)
        if url == "https://example.com/styles.css":
            return DummyResponse(css, 200)
        raise requests.RequestException("unexpected url")

    monkeypatch.setattr("app.services.scraper.requests.get", fake_get)
    colors, fonts, _button = _requests_extract("https://example.com")
    assert "#123456" in [c.lower() for c in colors]
    assert any("IBM Plex Sans" in font for font in fonts)


def test_playwright_extract_maps_browser_missing(monkeypatch):
    class FakePlaywrightError(Exception):
        pass

    class FakeChromium:
        def launch(self, *args, **kwargs):
            raise FakePlaywrightError("Executable doesn't exist at /tmp/chromium")

    class FakeRunner:
        chromium = FakeChromium()

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    def fake_sync_playwright():
        return FakeRunner()

    monkeypatch.setitem(
        __import__("sys").modules,
        "playwright.sync_api",
        types.SimpleNamespace(Error=FakePlaywrightError, sync_playwright=fake_sync_playwright),
    )

    with pytest.raises(ScrapeFailure) as exc:
        _playwright_extract("https://example.com")
    assert exc.value.code == "browser_missing"
