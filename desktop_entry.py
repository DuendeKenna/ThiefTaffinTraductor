"""
Standalone Binary Entrypoint for Keeper's Desk (PyInstaller -> Windows / Linux / macOS).
Starts the embedded FastAPI + Uvicorn server and opens the default browser automatically.
"""

from __future__ import annotations

import os
import pathlib
import platform
import socket
import sys
import threading
import time
import webbrowser

# Ensure backend package is importable both in source and frozen modes
if not getattr(sys, "frozen", False):
    _backend = pathlib.Path(__file__).resolve().parent / "backend"
    if str(_backend) not in sys.path:
        sys.path.insert(0, str(_backend))

import uvicorn
from app.main import app  # noqa: E402

HOST = "127.0.0.1"
PORT = int(os.environ.get("KEEPERS_DESK_PORT", "8000"))
URL = f"http://{HOST}:{PORT}"


def _is_port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.4)
        return s.connect_ex((host, port)) == 0


def _open_browser_when_ready() -> None:
    for _ in range(40):
        if _is_port_open(HOST, PORT):
            webbrowser.open(URL)
            return
        time.sleep(0.25)


def main() -> None:
    if _is_port_open(HOST, PORT):
        print(f"[Keeper's Desk] Ya está corriendo en {URL}. Abriendo navegador...")
        webbrowser.open(URL)
        return

    print("=" * 64)
    print(f"  Keeper's Desk — Traductor Thief 1 & 2 | {platform.system()}")
    print(f"  Servidor local: {URL} (cerrá esta ventana o Ctrl+C para salir)")
    print("=" * 64)

    threading.Thread(target=_open_browser_when_ready, daemon=True).start()
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")


if __name__ == "__main__":
    main()
