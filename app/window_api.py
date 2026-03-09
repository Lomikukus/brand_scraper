from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from typing import Any

import webview


@dataclass
class DesktopWindowAPI:
    _window: Any | None = None
    _lock: Lock = field(default_factory=Lock)
    _is_maximized: bool = False

    def bind_window(self, window: Any) -> None:
        with self._lock:
            self._window = window

    def close_window(self) -> None:
        with self._lock:
            if self._window is not None:
                self._window.destroy()

    def toggle_maximized(self) -> None:
        with self._lock:
            if self._window is None:
                return
            if self._is_maximized:
                self._window.restore()
                self._is_maximized = False
                return
            self._window.maximize()
            self._is_maximized = True

    def toggle_fullscreen(self) -> None:
        with self._lock:
            if self._window is not None:
                self._window.toggle_fullscreen()

    def _ensure_html_filename(self, filename: str) -> str:
        clean = (filename or "email-export.html").strip() or "email-export.html"
        if not clean.lower().endswith(".html"):
            clean = f"{clean}.html"
        return clean

    def _make_unique_path(self, directory: Path, filename: str) -> Path:
        base = Path(filename).stem
        suffix = Path(filename).suffix or ".html"
        candidate = directory / f"{base}{suffix}"
        counter = 1
        while candidate.exists():
            candidate = directory / f"{base}-{counter}{suffix}"
            counter += 1
        return candidate

    def save_exported_html(self, html_content: str, filename: str = "email-export.html") -> dict[str, Any]:
        with self._lock:
            if self._window is None:
                return {"saved": False, "reason": "window_unavailable"}

            normalized_name = self._ensure_html_filename(filename)
            target: Path | None = None

            try:
                file_path = self._window.create_file_dialog(
                    webview.SAVE_DIALOG,
                    save_filename=normalized_name,
                    file_types=("HTML Files (*.html)",),
                )
            except TypeError:
                # Compatibility fallback for older pywebview signatures.
                file_path = self._window.create_file_dialog(webview.SAVE_DIALOG, save_filename=normalized_name)
            except Exception:
                file_path = None

            if file_path:
                raw_target = file_path[0] if isinstance(file_path, (list, tuple)) else file_path
                target = Path(str(raw_target))

            # Reliable fallback for desktop builds: always save into ~/Downloads.
            if target is None:
                downloads_dir = Path.home() / "Downloads"
                downloads_dir.mkdir(parents=True, exist_ok=True)
                target = self._make_unique_path(downloads_dir, normalized_name)

            with open(target, "w", encoding="utf-8") as fp:
                fp.write(html_content or "")

            return {"saved": True, "path": str(target)}
