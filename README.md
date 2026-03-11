# AI-Powered HTML Email Builder (Desktop)

Portable desktop app using `pywebview` + `Flask` + `GrapesJS` to build HTML emails, scrape design styles from a target URL, refine themes with AI, prompt-edit templates, and export standalone inlined email HTML.

## Features

- Native desktop window (`pywebview`)
- Local Flask backend on random localhost port
- Drag-and-drop email builder (GrapesJS preset newsletter + quick addable elements)
- Two-stage scraping pipeline:
  - deterministic extraction (`Playwright` + `requests/BeautifulSoup`)
  - optional AI theme refiner (cloud or Ollama)
- Auto fallback to headed external Chromium when headless scraping is blocked/low-confidence
- Prompt-based email edits that preserve current brand theme context
- One-click HTML export saved to Downloads
- PyInstaller onefile packaging with bundled Playwright Chromium runtime

## Quickstart

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
python main.py
```

## AI configuration

By default AI is off (`AI_PROVIDER=off`).
You can configure providers directly in the app under the **Settings** panel.
Saving settings writes values to a local `.env` file.

### Cloud provider (OpenRouter example)

```bash
export AI_PROVIDER=cloud
export AI_CLOUD_API_KEY=your_key
export AI_CLOUD_BASE_URL=https://openrouter.ai/api/v1
export AI_CLOUD_MODEL=openai/gpt-4.1-mini
```

### Ollama provider

```bash
export AI_PROVIDER=ollama
export AI_OLLAMA_BASE_URL=http://127.0.0.1:11434
export AI_OLLAMA_MODEL=llama3.1
```

Fallback order is provider-aware:
- `cloud` -> `ollama` -> deterministic-only
- `ollama` -> `cloud` -> deterministic-only
- `off` -> deterministic-only

## Build onefile binary (Chromium bundled)

```bash
python build.py
```

What `build.py` does:
- installs Playwright Chromium into `./playwright-browsers`
- validates Chromium assets exist (fails fast if missing)
- packs Chromium assets into `./playwright-browsers.tar.gz`
- bundles `dist/` and the Chromium archive into the onefile artifact

Build outputs are emitted by PyInstaller into `release/`.

When the packaged app starts for the first time, it extracts bundled Chromium to:
- `~/.ai_email_builder/runtime/playwright-browsers/<hash>/`

Subsequent launches reuse the extracted runtime unless the bundled archive hash changes.

## API contracts

- `GET /health` -> `{ "status": "ok" }`
- `POST /api/scrape-styles` with `{ "url": "https://example.com" }`
  - includes `confidence`, `evidence`, `engine_chain`, `theme`
  - may return `{ "needs_interaction": true, "session_id": "...", ... }` for headed capture
- `POST /api/scrape-session/start` with `{ "url": "..." }`
- `POST /api/scrape-session/capture` with `{ "session_id": "..." }`
- `POST /api/scrape-session/cancel` with `{ "session_id": "..." }`
- `POST /api/refine-theme` with `{ "raw_signals": {...}, "base_theme": {...} }`
- `POST /api/prompt-edit-email` with `{ "html": "...", "css": "...", "theme": {...}, "prompt": "..." }`
- `GET /api/settings` -> current AI settings
- `POST /api/settings` -> save AI settings to `.env`
- `POST /api/export-email` with `{ "html": "...", "css": "..." }`
- `POST /api/export-email-save` with `{ "html": "...", "css": "..." }`

## Notes

- End users do not need to install Chromium manually when using the packaged app.
- Python 3.13 macOS builds are supported through runtime archive extraction (avoids packaging-time Chromium signing failures).
- Native builds are required per OS: Windows build for `.exe`, macOS build for `.app` packaging behavior.
