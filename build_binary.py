#!/usr/bin/env python3
"""
Cross-platform PyInstaller build script for ThiefTaffinTraductor / Keeper's Desk (Windows, Linux, macOS).
Produces a standalone portable binary in `dist/TTT(.exe)` with `frontend/dist` embedded.
"""

from __future__ import annotations

import os
import pathlib
import platform
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent
FRONTEND_DIR = ROOT / "frontend"
FRONTEND_DIST = FRONTEND_DIR / "dist"


def main() -> None:
    # 1. Ensure frontend is built
    if not FRONTEND_DIST.exists():
        print("[Build] Compilando frontend (Vite)...")
        npm_cmd = "npm.cmd" if platform.system() == "Windows" else "npm"
        subprocess.run([npm_cmd, "install"], cwd=str(FRONTEND_DIR), check=True)
        subprocess.run([npm_cmd, "run", "build"], cwd=str(FRONTEND_DIR), check=True)

    # 2. Run PyInstaller
    sep = ";" if platform.system() == "Windows" else ":"
    add_data_arg = f"{FRONTEND_DIST}{sep}frontend/dist"
    angelloader_dir = ROOT / "angelloader"
    version_file = ROOT / "VERSION"
    icon_path = ROOT / "assets" / "ttt.ico"

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--name",
        "TTT",
    ]
    if platform.system() == "Windows" and icon_path.exists():
        cmd.extend(["--icon", str(icon_path)])
    if angelloader_dir.exists():
        cmd.extend(["--add-data", f"{angelloader_dir}{sep}angelloader"])
    if version_file.exists():
        cmd.extend(["--add-data", f"{version_file}{sep}."])

    cmd.extend([
        "--paths",
        str(ROOT / "backend"),
        "--add-data",
        add_data_arg,
        "--collect-all",
        "imageio_ffmpeg",
        "--collect-all",
        "ctranslate2",
        "--collect-all",
        "sentencepiece",
        "--hidden-import",
        "uvicorn.logging",
        "--hidden-import",
        "uvicorn.loops",
        "--hidden-import",
        "uvicorn.loops.auto",
        "--hidden-import",
        "uvicorn.protocols",
        "--hidden-import",
        "uvicorn.protocols.http",
        "--hidden-import",
        "uvicorn.protocols.http.auto",
        "--hidden-import",
        "uvicorn.protocols.websockets",
        "--hidden-import",
        "uvicorn.protocols.websockets.auto",
        "--hidden-import",
        "uvicorn.lifespan",
        "--hidden-import",
        "uvicorn.lifespan.on",
        str(ROOT / "desktop_entry.py"),
    ])

    print("[Build] Ejecutando PyInstaller...")
    subprocess.run(cmd, cwd=str(ROOT), check=True)

    ext = ".exe" if platform.system() == "Windows" else ""
    out_bin = ROOT / "dist" / f"TTT{ext}"
    print(f"\n[Build] ¡Binario generado con éxito!: {out_bin}")


if __name__ == "__main__":
    main()
