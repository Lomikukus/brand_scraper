from __future__ import annotations

from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

from app.services.ai_refiner import prompt_edit_email_with_ai, refine_theme_with_ai
from app.services.exporter import export_email_html, save_export_to_downloads
from app.services.scraper import (
    ScrapeFailure,
    cancel_scrape_session,
    capture_scrape_session,
    scrape_session_status,
    scrape_styles,
    start_scrape_session,
)
from app.services.theme_library import apply_theme, delete_theme, list_themes, rename_theme, save_theme
from app.utils.settings_store import get_settings, load_env_file, save_settings



def _format_scrape_result(result: dict) -> dict:
    theme = result["theme"]
    meta = result.get("meta", {})
    return {
        "colors": theme["palette"].get("all", []),
        "fonts": theme["typography"].get("all", []),
        "buttons": {
            "primary": theme.get("buttonPrimary", {}),
            "secondary": theme.get("buttonSecondary", {}),
        },
        "meta": meta,
        "warnings": result.get("warnings", []),
        "theme": theme,
        "confidence": result.get("confidence", 0.0),
        "evidence": result.get("evidence", {"colors": [], "fonts": [], "buttons": [], "tokens": [], "logos": []}),
        "engine_chain": result.get("engine_chain", []),
        "raw_signals": result.get("raw_signals", {}),
        "interaction_completed": result.get("interaction_completed", False),
        "session_meta": result.get("session_meta", {}),
        "logo_candidates": result.get("logo_candidates", []),
        "selected_logo_url": result.get("selected_logo_url"),
        "provider_configured": meta.get("provider_configured", "off") if isinstance(meta, dict) else "off",
        "provider_used": meta.get("provider_used", "off") if isinstance(meta, dict) else "off",
        "provider_warnings": meta.get("provider_warnings", []) if isinstance(meta, dict) else [],
        "logo_url": (
            theme.get("sourceMeta", {}).get("logoUrl")
            if isinstance(theme.get("sourceMeta"), dict)
            else None
        ),
    }



def create_app(dist_dir: Path) -> Flask:
    load_env_file()
    app = Flask(__name__, static_folder=str(dist_dir), static_url_path="")

    @app.get("/health")
    def health() -> tuple[dict[str, str], int]:
        return {"status": "ok"}, 200

    @app.post("/api/scrape-styles")
    def scrape_styles_endpoint():
        payload = request.get_json(silent=True) or {}
        url = (payload.get("url") or "").strip()
        if not url:
            return jsonify({"error": {"code": "invalid_request", "message": "Field 'url' is required."}}), 400

        try:
            result = scrape_styles(url)
            return jsonify(result)
        except ScrapeFailure as exc:
            return jsonify({"error": {"code": exc.code, "message": exc.message}}), 422
        except Exception:
            return jsonify({"error": {"code": "internal_error", "message": "Failed to start scrape."}}), 500

    @app.post("/api/scrape-session/start")
    def scrape_session_start_endpoint():
        payload = request.get_json(silent=True) or {}
        url = (payload.get("url") or "").strip()
        if not url:
            return jsonify({"error": {"code": "invalid_request", "message": "Field 'url' is required."}}), 400
        try:
            return jsonify(start_scrape_session(url))
        except ScrapeFailure as exc:
            return jsonify({"error": {"code": exc.code, "message": exc.message}}), 422
        except Exception:
            return jsonify({"error": {"code": "internal_error", "message": "Failed to start scrape session."}}), 500

    @app.get("/api/scrape-session/status")
    def scrape_session_status_endpoint():
        session_id = (request.args.get("session_id") or "").strip()
        if not session_id:
            return jsonify({"error": {"code": "invalid_request", "message": "Query param 'session_id' is required."}}), 400

        try:
            status = scrape_session_status(session_id)
            if "result" in status:
                return jsonify(
                    {
                        "state": status["state"],
                        "result": _format_scrape_result(status["result"]),
                        "session_meta": status.get("session_meta", {}),
                    }
                )
            return jsonify(status)
        except ScrapeFailure as exc:
            return jsonify({"error": {"code": exc.code, "message": exc.message}}), 422
        except Exception:
            return jsonify({"error": {"code": "internal_error", "message": "Failed to read scrape session status."}}), 500

    @app.post("/api/scrape-session/capture")
    def scrape_session_capture_endpoint():
        payload = request.get_json(silent=True) or {}
        session_id = (payload.get("session_id") or "").strip()
        if not session_id:
            return jsonify({"error": {"code": "invalid_request", "message": "Field 'session_id' is required."}}), 400
        try:
            result = capture_scrape_session(session_id)
            return jsonify(_format_scrape_result(result))
        except ScrapeFailure as exc:
            return jsonify({"error": {"code": exc.code, "message": exc.message}}), 422
        except Exception:
            return jsonify({"error": {"code": "internal_error", "message": "Failed to capture scrape session."}}), 500

    @app.post("/api/scrape-session/cancel")
    def scrape_session_cancel_endpoint():
        payload = request.get_json(silent=True) or {}
        session_id = (payload.get("session_id") or "").strip()
        if not session_id:
            return jsonify({"error": {"code": "invalid_request", "message": "Field 'session_id' is required."}}), 400
        ok = cancel_scrape_session(session_id)
        return jsonify({"cancelled": ok})

    @app.post("/api/refine-theme")
    def refine_theme_endpoint():
        payload = request.get_json(silent=True) or {}
        raw_signals = payload.get("raw_signals")
        base_theme = payload.get("base_theme")

        if not isinstance(raw_signals, dict) or not isinstance(base_theme, dict):
            return jsonify(
                {
                    "error": {
                        "code": "invalid_request",
                        "message": "Fields 'raw_signals' and 'base_theme' must be objects.",
                    }
                }
            ), 400

        result = refine_theme_with_ai(raw_signals, base_theme)
        return jsonify(result)

    @app.post("/api/prompt-edit-email")
    def prompt_edit_email_endpoint():
        payload = request.get_json(silent=True) or {}
        html = payload.get("html")
        css = payload.get("css")
        theme = payload.get("theme")
        prompt = payload.get("prompt")

        if not isinstance(html, str) or not isinstance(css, str) or not isinstance(prompt, str):
            return jsonify(
                {
                    "error": {
                        "code": "invalid_request",
                        "message": "Fields 'html', 'css', and 'prompt' must be strings.",
                    }
                }
            ), 400

        context = {
            "html": html,
            "css": css,
            "theme": theme if isinstance(theme, dict) else {},
        }
        result = prompt_edit_email_with_ai(context, prompt)
        return jsonify(result)

    @app.get("/api/themes")
    def themes_list_endpoint():
        return jsonify({"themes": list_themes()})

    @app.post("/api/themes")
    def themes_save_endpoint():
        payload = request.get_json(silent=True) or {}
        name = payload.get("name")
        theme = payload.get("theme")
        metadata = payload.get("metadata", {})
        if not isinstance(name, str) or not isinstance(theme, dict):
            return jsonify({"error": {"code": "invalid_request", "message": "Fields 'name' and 'theme' are required."}}), 400
        item = save_theme(name=name, theme=theme, metadata=metadata if isinstance(metadata, dict) else {})
        return jsonify(item)

    @app.post("/api/themes/apply")
    def themes_apply_endpoint():
        payload = request.get_json(silent=True) or {}
        theme_id = payload.get("id")
        if not isinstance(theme_id, str):
            return jsonify({"error": {"code": "invalid_request", "message": "Field 'id' is required."}}), 400
        item = apply_theme(theme_id)
        if not item:
            return jsonify({"error": {"code": "not_found", "message": "Theme not found."}}), 404
        return jsonify(item)

    @app.post("/api/themes/rename")
    def themes_rename_endpoint():
        payload = request.get_json(silent=True) or {}
        theme_id = payload.get("id")
        name = payload.get("name")
        if not isinstance(theme_id, str) or not isinstance(name, str):
            return jsonify({"error": {"code": "invalid_request", "message": "Fields 'id' and 'name' are required."}}), 400
        ok = rename_theme(theme_id, name)
        return jsonify({"renamed": ok})

    @app.post("/api/themes/delete")
    def themes_delete_endpoint():
        payload = request.get_json(silent=True) or {}
        theme_id = payload.get("id")
        if not isinstance(theme_id, str):
            return jsonify({"error": {"code": "invalid_request", "message": "Field 'id' is required."}}), 400
        ok = delete_theme(theme_id)
        return jsonify({"deleted": ok})

    @app.post("/api/export-email")
    def export_email_endpoint():
        payload = request.get_json(silent=True) or {}
        html = payload.get("html") or ""
        css = payload.get("css") or ""
        if not isinstance(html, str) or not isinstance(css, str):
            return jsonify({"error": {"code": "invalid_request", "message": "Fields 'html' and 'css' must be strings."}}), 400

        exported = export_email_html(html, css)
        return jsonify(exported)

    @app.post("/api/export-email-save")
    def export_email_save_endpoint():
        payload = request.get_json(silent=True) or {}
        html = payload.get("html") or ""
        css = payload.get("css") or ""
        if not isinstance(html, str) or not isinstance(css, str):
            return jsonify({"error": {"code": "invalid_request", "message": "Fields 'html' and 'css' must be strings."}}), 400

        saved = save_export_to_downloads(html, css)
        return jsonify(saved)

    @app.get("/api/settings")
    def settings_get_endpoint():
        return jsonify(get_settings())

    @app.post("/api/settings")
    def settings_save_endpoint():
        payload = request.get_json(silent=True) or {}
        if not isinstance(payload, dict):
            return jsonify({"error": {"code": "invalid_request", "message": "Settings payload must be an object."}}), 400
        saved = save_settings(payload)
        return jsonify(saved)

    @app.get("/")
    def index():
        return send_from_directory(dist_dir, "index.html")

    @app.get("/<path:path>")
    def static_proxy(path: str):
        if (dist_dir / path).exists():
            return send_from_directory(dist_dir, path)
        return send_from_directory(dist_dir, "index.html")

    return app
