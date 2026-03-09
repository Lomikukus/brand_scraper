from __future__ import annotations

from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

from app.services.exporter import export_email_html, save_export_to_downloads
from app.services.scraper import ScrapeFailure, scrape_styles



def create_app(dist_dir: Path) -> Flask:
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
            theme = scrape_styles(url)
            return jsonify(
                {
                    "colors": theme["palette"].get("all", []),
                    "fonts": theme["typography"].get("all", []),
                    "buttons": {
                        "primary": theme.get("buttonPrimary", {}),
                        "secondary": theme.get("buttonSecondary", {}),
                    },
                    "meta": theme.get("sourceMeta", {}),
                    "warnings": theme.get("sourceMeta", {}).get("warnings", []),
                    "theme": theme,
                }
            )
        except ScrapeFailure as exc:
            return jsonify({"error": {"code": exc.code, "message": exc.message}}), 422
        except Exception:
            return jsonify({"error": {"code": "internal_error", "message": "Failed to scrape styles."}}), 500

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

    @app.get("/")
    def index():
        return send_from_directory(dist_dir, "index.html")

    @app.get("/<path:path>")
    def static_proxy(path: str):
        if (dist_dir / path).exists():
            return send_from_directory(dist_dir, path)
        return send_from_directory(dist_dir, "index.html")

    return app
