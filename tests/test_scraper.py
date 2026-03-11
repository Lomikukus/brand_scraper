from __future__ import annotations

import pytest

from app.services.scraper import (
    ScrapeFailure,
    _compact_ai_signals,
    _extract_static_signals,
    capture_scrape_session,
    scrape_session_status,
    scrape_styles,
    start_scrape_session,
)



def test_scrape_styles_invalid_url_raises():
    with pytest.raises(ScrapeFailure) as exc:
        scrape_styles("not-a-url")
    assert exc.value.code == "invalid_url"



def test_start_scrape_session_fails_when_runtime_unavailable(monkeypatch):
    monkeypatch.setenv("PLAYWRIGHT_RUNTIME_ERROR", "archive extraction failed")
    with pytest.raises(ScrapeFailure) as exc:
        start_scrape_session("https://example.com")
    assert exc.value.code == "playwright_runtime_error"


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
        lambda _sid: {
            "ok": True,
            "state": "loading",
            "instructions": "wait",
            "session_meta": {"state": "loading", "auto_capture_attempts": 1, "max_auto_capture_attempts": 5},
        },
    )
    monkeypatch.setattr("app.services.scraper.SESSION_MANAGER.consume_if_done", lambda _sid: None)

    status = scrape_session_status("sess-1")
    assert status["state"] == "loading"
    assert "session_meta" in status


def test_scrape_session_status_session_not_found_returns_failed(monkeypatch):
    monkeypatch.setattr(
        "app.services.scraper.SESSION_MANAGER.status",
        lambda _sid: {"ok": False, "state": "not_found", "error": "session_not_found"},
    )
    monkeypatch.setattr("app.services.scraper.SESSION_MANAGER.consume_if_done", lambda _sid: None)

    status = scrape_session_status("missing")
    assert status["state"] == "failed"
    assert status["reason"] == "session_not_found"
    assert status["session_meta"]["phase"] == "expired"


def test_scrape_session_status_uses_cached_terminal_payload(monkeypatch):
    cached = {
        "ok": True,
        "cached": True,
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
        "session_meta": {"state": "auto_captured", "phase": "auto_capture", "auto_capture_attempts": 2},
    }
    monkeypatch.setattr("app.services.scraper.SESSION_MANAGER.status", lambda _sid: cached)
    monkeypatch.setattr("app.services.scraper.SESSION_MANAGER.consume_if_done", lambda _sid: None)
    monkeypatch.setattr(
        "app.services.scraper.refine_theme_with_ai",
        lambda raw, base: {
            "theme": base,
            "confidence_delta": 0.0,
            "provider": "off",
            "provider_configured": "cloud",
            "provider_used": "off",
            "provider_warnings": ["Provider cloud unavailable in environment."],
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
            "logo_candidates": [],
            "logo_url": None,
        },
    )

    status = scrape_session_status("sess-cached")
    assert status["state"] == "auto_captured"
    assert "result" in status
    assert status["result"]["session_meta"]["phase"] == "applying_theme"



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
            "session_meta": {"state": "auto_captured", "auto_capture_attempts": 2},
        },
    )
    monkeypatch.setattr(
        "app.services.scraper.refine_theme_with_ai",
        lambda raw, base: {
            "theme": base,
            "confidence_delta": 0.0,
            "provider": "off",
            "provider_configured": "cloud",
            "provider_used": "off",
            "provider_warnings": ["Provider cloud unavailable in environment."],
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
            "logo_candidates": [],
            "logo_url": None,
        },
    )

    status = scrape_session_status("sess-1")
    assert status["state"] == "auto_captured"
    assert "result" in status
    assert "theme" in status["result"]
    assert "logo_candidates" in status["result"]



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
            "session_meta": {"state": "captured", "auto_capture_attempts": 1},
        },
    )
    monkeypatch.setattr(
        "app.services.scraper.refine_theme_with_ai",
        lambda raw, base: {
            "theme": base,
            "confidence_delta": 0.0,
            "provider": "off",
            "provider_configured": "cloud",
            "provider_used": "off",
            "provider_warnings": ["Provider cloud unavailable in environment."],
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
            "logo_candidates": [],
            "logo_url": None,
        },
    )

    result = capture_scrape_session("sess-1")
    assert result["interaction_completed"] is True
    assert "theme" in result


def test_extract_static_signals_logo_priority(monkeypatch):
    html = """
    <html>
      <head>
        <meta property="og:image" content="/og-brand.png" />
        <link rel="icon" href="/favicon.ico" />
      </head>
      <body>
        <header><img src="/header-logo.png" alt="Company logo" /></header>
      </body>
    </html>
    """

    class FakeResp:
        def __init__(self, text: str, status_code: int = 200):
            self.text = text
            self.status_code = status_code

    def fake_get(url, timeout=12, headers=None):
        if url.endswith(".css"):
            return FakeResp("")
        return FakeResp(html)

    monkeypatch.setattr("app.services.scraper.requests.get", fake_get)
    signals = _extract_static_signals("https://example.com")
    assert signals["logo_url"] == "https://example.com/header-logo.png"
    assert any(item["url"] == "https://example.com/og-brand.png" for item in signals["logo_candidates"])


def test_extract_static_signals_button_icon(monkeypatch):
    html = """
    <html>
      <body>
        <a class="button" href="#">
          Learn more
          <svg viewBox="0 0 10 10"><path d="M1 5h8M5 1l4 4-4 4"/></svg>
        </a>
      </body>
    </html>
    """

    class FakeResp:
        def __init__(self, text: str, status_code: int = 200):
            self.text = text
            self.status_code = status_code

    monkeypatch.setattr("app.services.scraper.requests.get", lambda *_args, **_kwargs: FakeResp(html))
    signals = _extract_static_signals("https://example.com")
    assert signals["buttons"]
    assert signals["buttons"][0]["iconSvgDataUri"].startswith("data:image/svg+xml;utf8,")


def test_compact_ai_signals_trims_large_payloads():
    raw = {
        "colors": [f"#{i:06X}" for i in range(60)],
        "fonts": [f"Font{i}" for i in range(20)],
        "buttons": [{"background": "#000000"} for _ in range(10)],
        "tokens": [{"name": f"c{i}", "value": "#000000"} for i in range(50)],
        "logos": [{"url": f"https://example.com/{i}.png", "source": "logo_selector", "score": 0.8} for i in range(20)],
    }
    compact = _compact_ai_signals(raw)
    assert len(compact["colors"]) <= 24
    assert len(compact["fonts"]) <= 10
    assert len(compact["buttons"]) <= 4
    assert len(compact["tokens"]) <= 20
    assert len(compact["logos"]) <= 10
