from __future__ import annotations

import sys
from pathlib import Path

from app.utils.paths import resource_path



def test_resource_path_dev_mode_points_to_repo_root():
    resolved = resource_path("dist")
    assert isinstance(resolved, Path)
    assert resolved.name == "dist"



def test_resource_path_pyinstaller_mode(monkeypatch):
    monkeypatch.setattr(sys, "_MEIPASS", "/tmp/mock-meipass", raising=False)
    resolved = resource_path("dist/index.html")
    assert str(resolved) == "/tmp/mock-meipass/dist/index.html"
