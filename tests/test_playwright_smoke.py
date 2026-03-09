from __future__ import annotations

import pytest


@pytest.mark.integration
def test_playwright_headed_session_smoke():
    pytest.skip("Headed browser smoke test is manual-only in CI/test environments.")
