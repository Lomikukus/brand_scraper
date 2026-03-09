from __future__ import annotations

import types

from app.services.ai_runtime import run_provider_fallback



def test_provider_fallback_uses_next_on_failure(monkeypatch):
    class FailProvider:
        name = "cloud"

        def available(self):
            return True

        def refine_theme(self, **kwargs):
            raise RuntimeError("boom")

    class OkProvider:
        name = "ollama"

        def available(self):
            return True

        def refine_theme(self, **kwargs):
            return {"ok": True}

    monkeypatch.setattr("app.services.ai_runtime._provider_chain", lambda: [FailProvider(), OkProvider()])

    payload, warnings, provider = run_provider_fallback(lambda p: p.refine_theme(raw_signals={}, base_theme={}))
    assert payload == {"ok": True}
    assert provider == "ollama"
    assert warnings



def test_provider_fallback_off_returns_none(monkeypatch):
    class Off:
        name = "off"

        def available(self):
            return False

    monkeypatch.setattr("app.services.ai_runtime._provider_chain", lambda: [Off()])

    payload, warnings, provider = run_provider_fallback(lambda p: {"x": 1})
    assert payload is None
    assert provider == "off"
    assert warnings == []
