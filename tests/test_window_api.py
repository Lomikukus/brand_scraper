from __future__ import annotations

from app.window_api import DesktopWindowAPI


class DummyWindow:
    def __init__(self):
        self.closed = False
        self.maximized = 0
        self.restored = 0
        self.fullscreen = 0

    def destroy(self):
        self.closed = True

    def maximize(self):
        self.maximized += 1

    def restore(self):
        self.restored += 1

    def toggle_fullscreen(self):
        self.fullscreen += 1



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
