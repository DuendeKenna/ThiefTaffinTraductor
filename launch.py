#!/usr/bin/env python3
"""
Universal Cross-Platform Launcher for Keeper's Desk (Windows, Linux, macOS).
- Auto-creates `backend/.venv` and installs `backend/requirements.txt` if missing.
- If port 8000 is already serving Keeper's Desk, simply opens the browser tab.
- Otherwise starts FastAPI/Uvicorn and opens `http://127.0.0.1:8000` once ready.
"""

from __future__ import annotations

import os
import pathlib
import platform
import socket
import subprocess
import sys
import threading
import time
import webbrowser

ROOT = pathlib.Path(__file__).resolve().parent
BACKEND_DIR = ROOT / "backend"
VENV_DIR = BACKEND_DIR / ".venv"
HOST = "127.0.0.1"
PORT = int(os.environ.get("KEEPERS_DESK_PORT", "8000"))
URL = f"http://{HOST}:{PORT}"


def venv_python() -> pathlib.Path:
    if platform.system() == "Windows":
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def is_port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.4)
        return s.connect_ex((host, port)) == 0


def ensure_venv() -> pathlib.Path:
    py = venv_python()
    if py.exists():
        return py
    print("[Keeper's Desk] Primera ejecución: creando entorno virtual Python...")
    subprocess.run([sys.executable, "-m", "venv", str(VENV_DIR)], check=True)
    req = BACKEND_DIR / "requirements.txt"
    if req.exists():
        print("[Keeper's Desk] Instalando dependencias desde backend/requirements.txt...")
        subprocess.run([str(py), "-m", "pip", "install", "--quiet", "-r", str(req)], check=True)
    return py


def ensure_frontend_dist() -> None:
    dist_index = ROOT / "frontend" / "dist" / "index.html"
    if dist_index.exists():
        return
    frontend_dir = ROOT / "frontend"
    npm_cmd = "npm.cmd" if platform.system() == "Windows" else "npm"
    print("[Keeper's Desk] Compilando interfaz web por primera vez (frontend/dist)...")
    try:
        subprocess.run([npm_cmd, "install"], cwd=str(frontend_dir), check=True)
        subprocess.run([npm_cmd, "run", "build"], cwd=str(frontend_dir), check=True)
    except FileNotFoundError:
        print(
            "[Keeper's Desk] AVISO: No se encontró 'npm' (Node.js) para compilar el frontend.\n"
            "Instalá Node.js 18+ y ejecutá 'cd frontend && npm install && npm run build',\n"
            "o descargá el binario listo para usar desde GitHub Releases."
        )


def open_browser_when_ready() -> None:
    for _ in range(40):
        if is_port_open(HOST, PORT):
            webbrowser.open(URL)
            return
        time.sleep(0.25)


def main() -> None:
    if is_port_open(HOST, PORT):
        print(f"[Keeper's Desk] Ya está corriendo en {URL}. Abriendo navegador...")
        webbrowser.open(URL)
        return

    ensure_frontend_dist()
    py = ensure_venv()
    env = os.environ.copy()
    env["PYTHONPATH"] = str(BACKEND_DIR)

    print("=" * 64)
    print(f"  Keeper's Desk — Traductor Thief 1 & 2 (ES-AR) | {platform.system()}")
    print(f"  Abriendo {URL} (Ctrl+C para cerrar)")
    print("=" * 64)

    threading.Thread(target=open_browser_when_ready, daemon=True).start()
    try:
        subprocess.run(
            [str(py), "-m", "uvicorn", "app.main:app", "--host", HOST, "--port", str(PORT)],
            cwd=str(ROOT),
            env=env,
        )
    except KeyboardInterrupt:
        print("\n[Keeper's Desk] Servidor detenido.")


if __name__ == "__main__":
    main()
