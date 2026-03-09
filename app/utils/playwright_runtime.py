from __future__ import annotations

import os
from pathlib import Path

from app.utils.paths import resource_path


def configure_playwright_browsers_path() -> Path:
    """Point Playwright to the bundled browsers directory when present."""
    browsers_dir = resource_path("playwright-browsers")
    if browsers_dir.exists():
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(browsers_dir)
    return browsers_dir
