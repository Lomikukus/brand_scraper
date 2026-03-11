from __future__ import annotations

import os
from pathlib import Path
import tarfile

from app.utils.playwright_runtime import configure_playwright_browsers_path


def _make_browsers_archive(archive_path: Path, marker_text: str = "ok") -> None:
    payload_root = archive_path.parent / "payload"
    browser_file = payload_root / "playwright-browsers" / "chromium-1169" / "marker.txt"
    browser_file.parent.mkdir(parents=True, exist_ok=True)
    browser_file.write_text(marker_text, encoding="utf-8")
    with tarfile.open(archive_path, "w:gz") as tar:
        tar.add(payload_root / "playwright-browsers", arcname="playwright-browsers")


def test_configure_playwright_browsers_path_sets_env_when_unpacked_present(monkeypatch, tmp_path):
    browsers_dir = tmp_path / "playwright-browsers"
    browsers_dir.mkdir()
    monkeypatch.setattr("app.utils.playwright_runtime.resource_path", lambda _: browsers_dir)
    monkeypatch.delenv("PLAYWRIGHT_BROWSERS_PATH", raising=False)
    monkeypatch.delenv("PLAYWRIGHT_RUNTIME_ERROR", raising=False)

    result = configure_playwright_browsers_path()

    assert result == browsers_dir
    assert os.environ.get("PLAYWRIGHT_BROWSERS_PATH") == str(browsers_dir)
    assert os.environ.get("PLAYWRIGHT_RUNTIME_ERROR") is None


def test_configure_playwright_browsers_path_extracts_archive_once_and_reuses(monkeypatch, tmp_path):
    archive = tmp_path / "playwright-browsers.tar.gz"
    _make_browsers_archive(archive, marker_text="first")

    runtime_root = tmp_path / "runtime-root"
    missing = tmp_path / "missing-browsers"

    def fake_resource(name: str) -> Path:
        if name == "playwright-browsers":
            return missing
        if name == "playwright-browsers.tar.gz":
            return archive
        raise AssertionError(f"unexpected resource request: {name}")

    monkeypatch.setattr("app.utils.playwright_runtime.resource_path", fake_resource)
    monkeypatch.setattr("app.utils.playwright_runtime._runtime_root", lambda: runtime_root)
    monkeypatch.delenv("PLAYWRIGHT_BROWSERS_PATH", raising=False)
    monkeypatch.delenv("PLAYWRIGHT_RUNTIME_ERROR", raising=False)

    first = configure_playwright_browsers_path()
    second = configure_playwright_browsers_path()

    assert first == second
    assert first.exists()
    assert (first / ".extracted-ok").exists()
    assert (first / "chromium-1169" / "marker.txt").read_text(encoding="utf-8") == "first"
    assert os.environ.get("PLAYWRIGHT_BROWSERS_PATH") == str(first)
    dirs = [p for p in runtime_root.iterdir() if p.is_dir()]
    assert len(dirs) == 1


def test_configure_playwright_browsers_path_hash_change_replaces_old_runtime(monkeypatch, tmp_path):
    archive = tmp_path / "playwright-browsers.tar.gz"
    _make_browsers_archive(archive, marker_text="v1")

    runtime_root = tmp_path / "runtime-root"
    missing = tmp_path / "missing-browsers"

    def fake_resource(name: str) -> Path:
        if name == "playwright-browsers":
            return missing
        if name == "playwright-browsers.tar.gz":
            return archive
        raise AssertionError(f"unexpected resource request: {name}")

    monkeypatch.setattr("app.utils.playwright_runtime.resource_path", fake_resource)
    monkeypatch.setattr("app.utils.playwright_runtime._runtime_root", lambda: runtime_root)
    monkeypatch.delenv("PLAYWRIGHT_BROWSERS_PATH", raising=False)
    monkeypatch.delenv("PLAYWRIGHT_RUNTIME_ERROR", raising=False)

    first = configure_playwright_browsers_path()
    _make_browsers_archive(archive, marker_text="v2")
    second = configure_playwright_browsers_path()

    assert first != second
    assert not first.exists()
    assert second.exists()
    assert (second / "chromium-1169" / "marker.txt").read_text(encoding="utf-8") == "v2"


def test_configure_playwright_browsers_path_sets_runtime_error_on_bad_archive(monkeypatch, tmp_path):
    archive = tmp_path / "playwright-browsers.tar.gz"
    archive.write_text("not-a-tar", encoding="utf-8")
    runtime_root = tmp_path / "runtime-root"
    missing = tmp_path / "missing-browsers"

    def fake_resource(name: str) -> Path:
        if name == "playwright-browsers":
            return missing
        if name == "playwright-browsers.tar.gz":
            return archive
        raise AssertionError(f"unexpected resource request: {name}")

    monkeypatch.setattr("app.utils.playwright_runtime.resource_path", fake_resource)
    monkeypatch.setattr("app.utils.playwright_runtime._runtime_root", lambda: runtime_root)
    monkeypatch.delenv("PLAYWRIGHT_BROWSERS_PATH", raising=False)
    monkeypatch.delenv("PLAYWRIGHT_RUNTIME_ERROR", raising=False)

    returned = configure_playwright_browsers_path()

    assert returned == archive
    assert os.environ.get("PLAYWRIGHT_BROWSERS_PATH") is None
    assert "Failed to prepare bundled Chromium runtime" in os.environ.get("PLAYWRIGHT_RUNTIME_ERROR", "")


def test_configure_playwright_browsers_path_handles_archive_wrapped_in_directory(monkeypatch, tmp_path):
    wrapper_dir = tmp_path / "playwright-browsers.tar.gz"
    wrapper_dir.mkdir(parents=True, exist_ok=True)
    archive = wrapper_dir / "playwright-browsers.tar.gz"
    _make_browsers_archive(archive, marker_text="wrapped")

    runtime_root = tmp_path / "runtime-root"
    missing = tmp_path / "missing-browsers"

    def fake_resource(name: str) -> Path:
        if name == "playwright-browsers":
            return missing
        if name == "playwright-browsers.tar.gz":
            return wrapper_dir
        raise AssertionError(f"unexpected resource request: {name}")

    monkeypatch.setattr("app.utils.playwright_runtime.resource_path", fake_resource)
    monkeypatch.setattr("app.utils.playwright_runtime._runtime_root", lambda: runtime_root)
    monkeypatch.delenv("PLAYWRIGHT_BROWSERS_PATH", raising=False)
    monkeypatch.delenv("PLAYWRIGHT_RUNTIME_ERROR", raising=False)

    extracted = configure_playwright_browsers_path()

    assert extracted.exists()
    assert (extracted / "chromium-1169" / "marker.txt").read_text(encoding="utf-8") == "wrapped"
    assert os.environ.get("PLAYWRIGHT_BROWSERS_PATH") == str(extracted)
    assert os.environ.get("PLAYWRIGHT_RUNTIME_ERROR") is None


def test_configure_playwright_browsers_path_does_not_set_when_missing(monkeypatch, tmp_path):
    missing = tmp_path / "missing"
    monkeypatch.setattr("app.utils.playwright_runtime.resource_path", lambda _name: missing)
    monkeypatch.delenv("PLAYWRIGHT_BROWSERS_PATH", raising=False)
    monkeypatch.delenv("PLAYWRIGHT_RUNTIME_ERROR", raising=False)

    configure_playwright_browsers_path()

    assert os.environ.get("PLAYWRIGHT_BROWSERS_PATH") is None
    assert os.environ.get("PLAYWRIGHT_RUNTIME_ERROR") is None
