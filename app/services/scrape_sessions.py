from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import sys
import threading
import uuid
from typing import Any
from urllib.parse import urlparse


@dataclass
class SessionEntry:
    session_id: str
    url: str
    domain: str
    playwright: Any
    browser: Any
    context: Any
    page: Any
    storage_state_path: Path


class ScrapeSessionManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, SessionEntry] = {}

    def _storage_root(self) -> Path:
        if getattr(sys, "frozen", False):
            root = Path.home() / ".ai_email_builder" / "scrape_storage"
        else:
            root = Path(__file__).resolve().parents[2] / ".scrape_storage"
        root.mkdir(parents=True, exist_ok=True)
        return root

    def _storage_state_for_domain(self, domain: str) -> Path:
        safe_domain = "".join(ch if ch.isalnum() or ch in {"-", "."} else "_" for ch in domain)
        return self._storage_root() / f"{safe_domain}.json"

    def start(self, url: str, timeout_ms: int = 45000) -> dict[str, str]:
        from playwright.sync_api import sync_playwright

        parsed = urlparse(url)
        domain = parsed.netloc or "unknown"
        storage_state_path = self._storage_state_for_domain(domain)

        p = sync_playwright().start()
        browser = p.chromium.launch(headless=False, args=["--disable-blink-features=AutomationControlled"])
        if storage_state_path.exists():
            context = browser.new_context(storage_state=str(storage_state_path))
        else:
            context = browser.new_context()

        page = context.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)

        session_id = str(uuid.uuid4())
        entry = SessionEntry(
            session_id=session_id,
            url=url,
            domain=domain,
            playwright=p,
            browser=browser,
            context=context,
            page=page,
            storage_state_path=storage_state_path,
        )

        with self._lock:
            self._sessions[session_id] = entry

        return {
            "session_id": session_id,
            "mode": "headed_external_chromium",
            "instructions": "A Chromium window is open. Complete login/challenge and then click 'Complete Headed Capture'.",
        }

    def get(self, session_id: str) -> SessionEntry | None:
        with self._lock:
            return self._sessions.get(session_id)

    def close(self, session_id: str) -> bool:
        with self._lock:
            entry = self._sessions.pop(session_id, None)

        if not entry:
            return False

        try:
            entry.context.storage_state(path=str(entry.storage_state_path))
        except Exception:
            pass

        for obj_name in ["page", "context", "browser", "playwright"]:
            obj = getattr(entry, obj_name, None)
            try:
                if obj_name == "playwright":
                    obj.stop()
                else:
                    obj.close()
            except Exception:
                pass

        return True
