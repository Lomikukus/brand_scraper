from __future__ import annotations

from pathlib import Path

from app.services.exporter import export_email_html, save_export_to_downloads



def test_export_email_returns_inlined_html():
    html = '<p class="x">Hello</p><a class="button" href="#">CTA</a>'
    css = '.x { color: #123456; font-size: 16px; }'

    result = export_email_html(html, css)
    inlined = result["inlined_html"].lower()

    assert result["filename"].endswith(".html")
    assert "style=\"" in inlined
    assert "<style" not in inlined
    assert ('text-align: center' in inlined) or ('align="center"' in inlined)



def test_save_export_to_downloads(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)

    result = save_export_to_downloads("<p>Hello</p>", ".x { color: red; }")

    assert result["saved"] == "true"
    saved_path = Path(result["path"])
    assert saved_path.exists()
    assert saved_path.suffix == ".html"
    assert saved_path.parent == (tmp_path / "Downloads")
