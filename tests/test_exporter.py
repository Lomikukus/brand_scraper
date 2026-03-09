from __future__ import annotations

from app.services.exporter import export_email_html



def test_export_email_returns_inlined_html():
    html = '<p class="x">Hello</p>'
    css = '.x { color: #123456; font-size: 16px; }'

    result = export_email_html(html, css)
    inlined = result["inlined_html"].lower()

    assert result["filename"].endswith(".html")
    assert "style=\"" in inlined
    assert "<style" not in inlined
