from __future__ import annotations

import webview

from app.api import create_app
from app.server import BackgroundWaitress
from app.utils.paths import resource_path
from app.utils.playwright_runtime import configure_playwright_browsers_path
from app.window_api import DesktopWindowAPI


def main() -> None:
    configure_playwright_browsers_path()

    dist_dir = resource_path("dist")
    app = create_app(dist_dir)
    server = BackgroundWaitress(app)
    port = server.start()
    desktop_api = DesktopWindowAPI()

    window = webview.create_window(
        title="AI-Powered HTML Email Builder",
        url=f"http://127.0.0.1:{port}",
        js_api=desktop_api,
        frameless=False,
        width=1366,
        height=860,
        min_size=(980, 640),
        text_select=True,
    )
    desktop_api.bind_window(window)

    try:
        webview.start(debug=False)
    finally:
        server.stop()


if __name__ == "__main__":
    main()
