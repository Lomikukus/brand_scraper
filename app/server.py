from __future__ import annotations

import socket
import threading
from typing import Optional

from waitress.server import create_server
from werkzeug.serving import BaseWSGIServer



def find_free_port(host: str = "127.0.0.1") -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        return int(sock.getsockname()[1])


class BackgroundWaitress:
    def __init__(self, app, host: str = "127.0.0.1", port: Optional[int] = None):
        self.host = host
        self.port = port or find_free_port(host)
        self._server: BaseWSGIServer | None = None
        self._thread: threading.Thread | None = None
        self._app = app

    def start(self) -> int:
        self._server = create_server(self._app, host=self.host, port=self.port, threads=8)

        def _run() -> None:
            assert self._server is not None
            self._server.run()

        self._thread = threading.Thread(target=_run, name="waitress-server", daemon=True)
        self._thread.start()
        return self.port

    def stop(self) -> None:
        if self._server is not None:
            self._server.close()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2)
