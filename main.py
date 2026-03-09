from __future__ import annotations

import os

import webview

from app.api import create_app
from app.server import BackgroundWaitress
from app.utils.paths import resource_path
from app.window_api import DesktopWindowAPI



def main() -> None:
    browsers_dir = resource_path("playwright-browsers")
    if browsers_dir.exists():
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(browsers_dir)

    dist_dir = resource_path("dist")
    app = create_app(dist_dir)
    server = BackgroundWaitress(app)
    port = server.start()
    window_api = DesktopWindowAPI()

    window = webview.create_window(
        title="AI-Powered HTML Email Builder",
        url=f"http://127.0.0.1:{port}",
        js_api=window_api,
        frameless=True,
        width=1366,
        height=860,
        min_size=(980, 640),
        text_select=True,
    )
    window_api.bind_window(window)

    try:
        webview.start(debug=False)
    finally:
        server.stop()


if __name__ == "__main__":
    main()
