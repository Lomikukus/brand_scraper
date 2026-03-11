from __future__ import annotations

import os
from pathlib import Path
import shutil
import tarfile
import hashlib
import inspect

from app.utils.paths import resource_path


_PLAYWRIGHT_RUNTIME_ERROR_ENV = "PLAYWRIGHT_RUNTIME_ERROR"
_PLAYWRIGHT_BROWSERS_PATH_ENV = "PLAYWRIGHT_BROWSERS_PATH"
_ARCHIVE_NAME = "playwright-browsers.tar.gz"


def _runtime_root() -> Path:
    root = Path.home() / ".ai_email_builder" / "runtime" / "playwright-browsers"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _archive_sha256(archive_path: Path) -> str:
    digest = hashlib.sha256()
    with archive_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_extract_tar(archive_path: Path, target_dir: Path) -> None:
    target_dir_resolved = target_dir.resolve()
    with tarfile.open(archive_path, "r:gz") as tar:
        for member in tar.getmembers():
            member_target = (target_dir / member.name).resolve()
            if target_dir_resolved != member_target and target_dir_resolved not in member_target.parents:
                raise RuntimeError("Archive contains invalid path traversal entry.")
        extract_kwargs: dict[str, str] = {}
        if "filter" in inspect.signature(tar.extractall).parameters:
            extract_kwargs["filter"] = "fully_trusted"
        tar.extractall(path=target_dir, **extract_kwargs)


def _cleanup_obsolete_dirs(root: Path, keep_name: str) -> None:
    for child in root.iterdir():
        if not child.is_dir():
            continue
        if child.name == keep_name:
            continue
        if child.name.startswith(".tmp-"):
            shutil.rmtree(child, ignore_errors=True)
            continue
        # Prune older extracted browser directories once the active one is ready.
        shutil.rmtree(child, ignore_errors=True)


def _prepare_archive_runtime(archive_path: Path) -> Path:
    runtime_root = _runtime_root()
    archive_hash = _archive_sha256(archive_path)[:16]
    target_dir = runtime_root / archive_hash
    sentinel = target_dir / ".extracted-ok"
    if sentinel.exists() and target_dir.exists():
        _cleanup_obsolete_dirs(runtime_root, archive_hash)
        return target_dir

    tmp_root = runtime_root / f".tmp-{archive_hash}-{os.getpid()}"
    shutil.rmtree(tmp_root, ignore_errors=True)
    tmp_root.mkdir(parents=True, exist_ok=True)

    try:
        _safe_extract_tar(archive_path, tmp_root)
        extracted_root = tmp_root / "playwright-browsers"
        source_dir = extracted_root if extracted_root.exists() else tmp_root
        if not source_dir.exists():
            raise RuntimeError("No browser payload found in extracted archive.")

        if target_dir.exists():
            shutil.rmtree(target_dir, ignore_errors=True)
        shutil.move(str(source_dir), str(target_dir))
        sentinel.write_text(f"archive={archive_path.name}\nhash={archive_hash}\n", encoding="utf-8")
        _cleanup_obsolete_dirs(runtime_root, archive_hash)
        return target_dir
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


def _resolve_archive_path() -> Path | None:
    resource = resource_path(_ARCHIVE_NAME)
    if resource.is_file():
        return resource

    # PyInstaller may treat --add-data destination as a directory, even if it
    # looks like a filename, producing: <_MEIPASS>/playwright-browsers.tar.gz/<file>.
    if resource.is_dir():
        nested = resource / _ARCHIVE_NAME
        if nested.is_file():
            return nested
        matches = sorted(resource.glob("*.tar.gz"))
        if matches:
            return matches[0]
    return None


def configure_playwright_browsers_path() -> Path:
    """Point Playwright to bundled browsers, extracting archive payloads when needed."""
    os.environ.pop(_PLAYWRIGHT_RUNTIME_ERROR_ENV, None)

    unpacked_browsers_dir = resource_path("playwright-browsers")
    if unpacked_browsers_dir.exists():
        os.environ[_PLAYWRIGHT_BROWSERS_PATH_ENV] = str(unpacked_browsers_dir)
        return unpacked_browsers_dir

    archive_path = _resolve_archive_path()
    if archive_path is not None:
        try:
            extracted = _prepare_archive_runtime(archive_path)
            os.environ[_PLAYWRIGHT_BROWSERS_PATH_ENV] = str(extracted)
            return extracted
        except Exception as exc:
            os.environ.pop(_PLAYWRIGHT_BROWSERS_PATH_ENV, None)
            os.environ[_PLAYWRIGHT_RUNTIME_ERROR_ENV] = (
                f"Failed to prepare bundled Chromium runtime from '{archive_path.name}': {exc}"
            )
            return archive_path

    return unpacked_browsers_dir
