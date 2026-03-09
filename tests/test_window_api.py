from __future__ import annotations

from pathlib import Path

from app.window_api import DesktopWindowAPI


class DummyWindow:
    def __init__(self):
        self.closed = False
        self.maximized = 0
        self.restored = 0
        self.fullscreen = 0
        self.save_target = None

    def destroy(self):
        self.closed = True

    def maximize(self):
        self.maximized += 1

    def restore(self):
        self.restored += 1

    def toggle_fullscreen(self):
        self.fullscreen += 1

    def create_file_dialog(self, _dialog_type, save_filename="", file_types=()):
        _ = file_types
        if self.save_target is False:
            return None
        return [self.save_target or save_filename]



def test_window_api_controls():
    api = DesktopWindowAPI()
    window = DummyWindow()
    api.bind_window(window)

    api.toggle_maximized()
    api.toggle_maximized()
    api.toggle_fullscreen()
    api.close_window()

    assert window.maximized == 1
    assert window.restored == 1
    assert window.fullscreen == 1
    assert window.closed is True


def test_window_api_save_exported_html(tmp_path):
    api = DesktopWindowAPI()
    window = DummyWindow()
    target = tmp_path / "out.html"
    window.save_target = str(target)
    api.bind_window(window)

    result = api.save_exported_html("<h1>Hello</h1>", "email.html")

    assert result["saved"] is True
    assert target.read_text(encoding="utf-8") == "<h1>Hello</h1>"


def test_window_api_save_exported_html_falls_back_to_downloads(monkeypatch, tmp_path):
    api = DesktopWindowAPI()
    window = DummyWindow()
    window.save_target = False
    api.bind_window(window)

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    downloads = tmp_path / "Downloads"
    result = api.save_exported_html("<h1>Fallback</h1>", "email-export")

    assert result["saved"] is True
    target = Path(result["path"])
    assert target.parent == downloads
    assert target.suffix == ".html"
    assert target.read_text(encoding="utf-8") == "<h1>Fallback</h1>"
