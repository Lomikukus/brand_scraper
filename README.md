# AI-Powered HTML Email Builder (Desktop)

Portable desktop app using `pywebview` + `Flask` + `GrapesJS` to build HTML emails, scrape design styles from a target URL, and export standalone inlined email HTML.

## Features

- Native frameless desktop window (`pywebview`)
- Local Flask backend on random localhost port
- Drag-and-drop email builder (GrapesJS preset newsletter)
- Style scraping with Playwright-first extraction and requests/BeautifulSoup fallback
- Table-friendly email wrapping and CSS inlining via juice-compatible path with premailer fallback
- PyInstaller onefile packaging

## Quickstart

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
python main.py
```

## Build onefile binary

```bash
python build.py
```

Build outputs are emitted by PyInstaller into `release/`.

## API contracts

- `GET /health` -> `{ "status": "ok" }`
- `POST /api/scrape-styles` with `{ "url": "https://example.com" }`
- `POST /api/export-email` with `{ "html": "...", "css": "...", "options": {} }`

## Notes

- Playwright browser runtime is downloaded during `build.py` (`chromium`) and bundled.
- Native builds are required per OS: Windows build for `.exe`, macOS build for `.app` packaging behavior.
