# AI-Powered HTML Email Builder (Desktop)

Portable desktop app using `pywebview` + `Flask` + `GrapesJS` to build HTML emails, scrape design styles from a target URL, and export standalone inlined email HTML.

## Features

- Native desktop window (`pywebview`)
- Local Flask backend on random localhost port
- Drag-and-drop email builder (GrapesJS preset newsletter + quick addable elements)
- Style scraping with Playwright-first extraction and requests/BeautifulSoup fallback
- Table-friendly email wrapping and CSS inlining via juice-compatible path with premailer fallback
- PyInstaller onefile packaging with bundled Playwright Chromium runtime

## Quickstart

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
python main.py
```

## Build onefile binary (Chromium bundled)

```bash
python build.py
```

What `build.py` does:
- installs Playwright Chromium into `./playwright-browsers`
- validates Chromium assets exist (fails fast if missing)
- bundles `dist/` and `playwright-browsers/` into the onefile artifact

Build outputs are emitted by PyInstaller into `release/`.

## API contracts

- `GET /health` -> `{ "status": "ok" }`
- `POST /api/scrape-styles` with `{ "url": "https://example.com" }`
- `POST /api/export-email` with `{ "html": "...", "css": "...", "options": {} }`

## Notes

- End users do not need to install Chromium manually when using the packaged app.
- Native builds are required per OS: Windows build for `.exe`, macOS build for `.app` packaging behavior.
