from __future__ import annotations

from pathlib import Path

from app.api import create_app



def _make_dist(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    dist.mkdir(parents=True, exist_ok=True)
    (dist / "index.html").write_text("<html><body>ok</body></html>", encoding="utf-8")
    (dist / "app.js").write_text("console.log('ok')", encoding="utf-8")
    return dist



def test_health_and_index(tmp_path):
    app = create_app(_make_dist(tmp_path))
    client = app.test_client()

    health = client.get("/health")
    assert health.status_code == 200
    assert health.get_json() == {"status": "ok"}

    index = client.get("/")
    assert index.status_code == 200
    assert b"ok" in index.data



def test_export_endpoint(tmp_path):
    app = create_app(_make_dist(tmp_path))
    client = app.test_client()

    res = client.post(
        "/api/export-email",
        json={"html": "<p class='a'>Hi</p>", "css": ".a{color:red;}"},
    )
    assert res.status_code == 200
    data = res.get_json()
    assert "inlined_html" in data
    assert data["filename"].endswith(".html")



def test_export_save_endpoint(tmp_path, monkeypatch):
    app = create_app(_make_dist(tmp_path))
    client = app.test_client()

    monkeypatch.setattr("app.api.save_export_to_downloads", lambda _html, _css: {"saved": "true", "path": "/tmp/x.html"})

    res = client.post(
        "/api/export-email-save",
        json={"html": "<p class='a'>Hi</p>", "css": ".a{color:red;}"},
    )
    assert res.status_code == 200
    data = res.get_json()
    assert data["saved"] == "true"
    assert data["path"].endswith(".html")



def test_scrape_endpoint_mocked(tmp_path, monkeypatch):
    app = create_app(_make_dist(tmp_path))
    client = app.test_client()

    monkeypatch.setattr(
        "app.api.scrape_styles",
        lambda _url: {
            "palette": {"all": ["#000000"], "primary": "#000000", "secondary": "#111111", "accent": "#222222"},
            "typography": {"all": ["Arial"]},
            "buttonPrimary": {"background": "#000000"},
            "buttonSecondary": {"background": "#ffffff"},
            "sourceMeta": {"warnings": []},
        },
    )

    res = client.post("/api/scrape-styles", json={"url": "https://example.com"})
    assert res.status_code == 200
    data = res.get_json()
    assert data["colors"] == ["#000000"]
