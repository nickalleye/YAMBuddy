"""Точка входа: поднять локальный сервер и открыть браузер."""
from __future__ import annotations

import argparse
import socket
import threading
import time
import webbrowser

import uvicorn

from .api import app


def _free_port(preferred: int = 8765) -> int:
    for port in range(preferred, preferred + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return preferred


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="yambuddy", description="Yandex Music playlist helper")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0, help="0 = подобрать свободный")
    parser.add_argument("--no-browser", action="store_true", help="не открывать браузер")
    args = parser.parse_args(argv)

    port = args.port or _free_port(8765)
    url = f"http://{args.host}:{port}/"
    print(f"YAMBuddy: {url}")

    if not args.no_browser:
        def _open() -> None:
            time.sleep(0.6)
            try:
                webbrowser.open(url)
            except Exception as e:  # noqa: BLE001
                print(f"не удалось открыть браузер: {e}")

        threading.Thread(target=_open, daemon=True).start()

    uvicorn.run(app, host=args.host, port=port, log_level="info")


if __name__ == "__main__":
    main()
