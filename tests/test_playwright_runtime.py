from __future__ import annotations

import os
from pathlib import Path

from app.utils.playwright_runtime import configure_playwright_browsers_path



def test_configure_playwright_browsers_path_sets_env_when_present(monkeypatch, tmp_path):
    browsers_dir = tmp_path / "playwright-browsers"
    browsers_dir.mkdir()
    monkeypatch.setattr("app.utils.playwright_runtime.resource_path", lambda _: browsers_dir)
    monkeypatch.delenv("PLAYWRIGHT_BROWSERS_PATH", raising=False)

    configure_playwright_browsers_path()

    assert os.environ.get("PLAYWRIGHT_BROWSERS_PATH") == str(browsers_dir)


def test_configure_playwright_browsers_path_does_not_set_when_missing(monkeypatch):
    missing = Path("/definitely-not-existing-playwright-dir")
    monkeypatch.setattr("app.utils.playwright_runtime.resource_path", lambda _: missing)
    monkeypatch.delenv("PLAYWRIGHT_BROWSERS_PATH", raising=False)

    configure_playwright_browsers_path()

    assert os.environ.get("PLAYWRIGHT_BROWSERS_PATH") is None
