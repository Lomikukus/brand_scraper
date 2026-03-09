from __future__ import annotations

from dataclasses import dataclass, field
from threading import Lock
from typing import Any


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
