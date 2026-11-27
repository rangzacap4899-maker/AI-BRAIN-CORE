"""Entry point: `python run.py` (or `python -m app`)."""

from __future__ import annotations

import argparse
import socket
import threading
import time
import urllib.request
import webbrowser

import uvicorn

from app import config


def _port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
        except OSError:
            return False
    return True


def _open_when_ready(url: str, attempts: int = 40) -> None:
    for _ in range(attempts):
        try:
            with urllib.request.urlopen(f"{url}/healthz", timeout=1) as resp:
                if resp.status == 200:
                    webbrowser.open(url)
                    return
        except Exception:
            time.sleep(0.25)


def main() -> None:
    parser = argparse.ArgumentParser(description="AI BRAIN CORE memory engine")
    parser.add_argument("--host", default=config.HOST)
    parser.add_argument("--port", type=int, default=config.PORT)
    parser.add_argument("--no-browser", action="store_true", help="do not open the console UI")
    parser.add_argument("--reload", action="store_true", help="auto-reload on code changes (dev)")
    args = parser.parse_args()

    port = args.port
    for candidate in range(args.port, args.port + 20):
        if _port_free(args.host, candidate):
            port = candidate
            break

    url = f"http://{args.host}:{port}"
    print(f"\n  AI BRAIN CORE · Unified Memory Engine")
    print(f"  Console : {url}")
    print(f"  API     : {url}/docs")
    print(f"  MCP     : {url}/mcp")
    print(f"  DB      : {config.DB_PATH}\n")

    if not args.no_browser:
        threading.Thread(target=_open_when_ready, args=(url,), daemon=True).start()

    uvicorn.run("app.main:app", host=args.host, port=port, reload=args.reload, log_level="info")


if __name__ == "__main__":
    main()
