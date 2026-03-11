from __future__ import annotations

import time

from app.services.scrape_sessions import ScrapeSessionManager
from app.services.scraper import SESSION_MANAGER, _quality_gate



def test_quality_gate_thresholds():
    ok, reasons = _quality_gate(
        {
            "colors": ["#111111"] * 20,
            "fonts": ["Arial"] * 3,
            "buttons": [{"background": "#111111"}],
            "tokens": [{"name": "x", "value": "#111111"}],
        },
        0.7,
    )
    assert ok is True
    assert reasons == []



def test_quality_gate_flags_low_signal():
    ok, reasons = _quality_gate({"colors": ["#111111"], "fonts": [], "buttons": [], "tokens": []}, 0.1)
    assert ok is False
    assert reasons



def test_session_manager_cancel_unknown():
    assert SESSION_MANAGER.close("non-existing") is False


class _FakeWorker:
    def __init__(self) -> None:
        self.cancel_calls = 0
        self.snap = {
            "state": "auto_captured",
            "reason": "stable_auto_capture",
            "instructions": "Styles auto-captured.",
            "error": None,
            "result": {
                "engine": "playwright_headed",
                "colors": ["#112233"] * 10,
                "fonts": ["Arial"] * 3,
                "buttons": [{"background": "#112233"}],
                "tokens": [{"name": "brand", "value": "#112233"}],
                "meta_colors": [],
                "page_url": "https://example.com",
            },
            "session_meta": {"state": "auto_captured", "phase": "auto_capture"},
        }

    def status_snapshot(self) -> dict:
        return self.snap

    def request(self, command: str, payload=None, timeout_s: float = 40.0) -> dict:
        if command == "cancel":
            self.cancel_calls += 1
            return {"ok": True}
        return {"ok": True}


def test_session_manager_completed_cache_returns_terminal_payload():
    manager = ScrapeSessionManager()
    worker = _FakeWorker()
    manager._sessions["s1"] = worker  # type: ignore[attr-defined]

    consumed = manager.consume_if_done("s1")
    assert consumed is not None
    assert consumed["ok"] is True
    assert worker.cancel_calls == 1

    cached = manager.status("s1")
    assert cached["ok"] is True
    assert cached["cached"] is True
    assert cached["state"] == "auto_captured"
    assert "result" in cached


def test_session_manager_close_removes_cached_session():
    manager = ScrapeSessionManager()
    manager._completed["s1"] = (time.time(), {"ok": True, "state": "captured", "result": {"colors": []}})  # type: ignore[attr-defined]
    assert manager.close("s1") is True
    assert manager.status("s1")["ok"] is False
