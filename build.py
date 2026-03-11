from __future__ import annotations

import os
from pathlib import Path
import platform
import subprocess
import sys
import tarfile


ROOT = Path(__file__).resolve().parent
DIST_DIR = ROOT / "dist"
BROWSERS_DIR = ROOT / "playwright-browsers"
BROWSERS_ARCHIVE = ROOT / "playwright-browsers.tar.gz"


def _add_data_arg(src: Path, dst: str) -> str:
    sep = ";" if os.name == "nt" else ":"
    return f"{src}{sep}{dst}"


def _install_chromium(env: dict[str, str]) -> None:
    subprocess.run(
        [sys.executable, "-m", "playwright", "install", "chromium"],
        check=True,
        cwd=ROOT,
        env=env,
    )


def _validate_bundled_chromium() -> None:
    if not BROWSERS_DIR.exists():
        raise SystemExit("Playwright browser directory is missing after install.")

    chromium_candidates = [p for p in BROWSERS_DIR.glob("**/*") if "chromium" in p.name.lower()]
    if not chromium_candidates:
        raise SystemExit(
            "Chromium assets were not found in playwright-browsers; build aborted to avoid shipping a broken app."
        )


def _pack_browsers_archive() -> None:
    if BROWSERS_ARCHIVE.exists():
        BROWSERS_ARCHIVE.unlink()

    with tarfile.open(BROWSERS_ARCHIVE, "w:gz") as tar:
        tar.add(BROWSERS_DIR, arcname="playwright-browsers")

    if not BROWSERS_ARCHIVE.exists() or BROWSERS_ARCHIVE.stat().st_size < 1024:
        raise SystemExit("Failed to create playwright-browsers.tar.gz archive.")


def run_build() -> None:
    if not DIST_DIR.exists():
        raise SystemExit("Missing dist folder. Build frontend assets first.")

    env = os.environ.copy()
    env["PLAYWRIGHT_BROWSERS_PATH"] = str(BROWSERS_DIR)

    _install_chromium(env)
    _validate_bundled_chromium()
    _pack_browsers_archive()

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "main.py",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        "brand_scraper",
        "--distpath",
        "release",
        "--workpath",
        "build",
        "--specpath",
        "build",
        "--collect-all",
        "playwright",
        "--collect-all",
        "webview",
        "--add-data",
        _add_data_arg(DIST_DIR, "dist"),
        "--add-data",
        _add_data_arg(BROWSERS_ARCHIVE, "."),
        "--hidden-import",
        "waitress",
        "--hidden-import",
        "app.api",
        "--hidden-import",
        "app.services.scraper",
        "--hidden-import",
        "app.services.exporter",
    ]

    icon_ico = ROOT / "assets" / "app.ico"
    icon_icns = ROOT / "assets" / "app.icns"
    if platform.system() == "Windows" and icon_ico.exists():
        cmd.extend(["--icon", str(icon_ico)])
    if platform.system() == "Darwin" and icon_icns.exists():
        cmd.extend(["--icon", str(icon_icns)])

    subprocess.run(cmd, check=True, cwd=ROOT, env=env)


if __name__ == "__main__":
    run_build()
