from __future__ import annotations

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
