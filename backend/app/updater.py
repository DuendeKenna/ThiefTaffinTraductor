"""
In-app GitHub Release Update Checker & Self-Updater for ThiefTaffinTraductor (TTT).
"""

from __future__ import annotations

import json
import os
import pathlib
import platform
import re
import stat
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from typing import Any

from .db import BUNDLE_DIR, DATA_DIR, ROOT_DIR

REPO_URL = "https://github.com/DuendeKenna/ThiefTaffinTraductor"
GITHUB_RELEASES_API = (
    "https://api.github.com/repos/DuendeKenna/ThiefTaffinTraductor/releases?per_page=8"
)


def get_app_version() -> str:
    """Read current semantic version from `VERSION` (bundled or repo root)."""
    for base in (BUNDLE_DIR, ROOT_DIR):
        vf = base / "VERSION"
        if vf.is_file():
            txt = vf.read_text(encoding="utf-8", errors="replace").strip()
            if txt:
                return txt.lstrip("vV")
    return "0.1.0-alpha.1"


def _parse_semver(v: str) -> tuple[int, int, int, int, int]:
    """
    Parse semantic versions like `v0.1.0-alpha.2`, `0.1.0-beta.1`, `0.1.0`
    so alpha < beta < stable compare cleanly.
    """
    clean = (v or "").strip().lstrip("vV")
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)(?:-(alpha|beta)\.(\d+))?", clean)
    if not m:
        return (0, 0, 0, -1, 0)
    pre_rank = {"alpha": 0, "beta": 1}.get(m.group(4) or "", 2)
    return (
        int(m.group(1)),
        int(m.group(2)),
        int(m.group(3)),
        pre_rank,
        int(m.group(5) or 0),
    )


def _select_platform_asset(assets: list[dict[str, Any]]) -> dict[str, Any] | None:
    sys_name = platform.system().lower()
    if sys_name == "windows":
        for a in assets:
            name = str(a.get("name", "")).lower()
            if name == "ttt.exe" or name.endswith(".exe"):
                return a
        return None
    if sys_name == "darwin":
        for a in assets:
            name = str(a.get("name", "")).lower()
            if "mac" in name or "darwin" in name:
                return a
        return None
    for a in assets:
        name = str(a.get("name", "")).lower()
        if "linux" in name or name == "ttt":
            return a
    return None


def check_for_updates() -> dict[str, Any]:
    """Query GitHub Releases API to check whether a newer version of TTT is published."""
    current = get_app_version()
    is_frozen = bool(getattr(sys, "frozen", False))
    base_resp: dict[str, Any] = {
        "current_version": current,
        "latest_version": current,
        "update_available": False,
        "release_url": f"{REPO_URL}/releases",
        "release_name": "",
        "release_notes": "",
        "asset_name": "",
        "asset_url": "",
        "asset_size": 0,
        "is_frozen": is_frozen,
        "repo_url": REPO_URL,
        "error": "",
    }

    req = urllib.request.Request(
        GITHUB_RELEASES_API,
        headers={
            "User-Agent": f"ThiefTaffinTraductor/{current}",
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            releases = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return base_resp
        base_resp["error"] = f"GitHub HTTP {exc.code}"
        return base_resp
    except Exception as exc:
        base_resp["error"] = f"Sin conexión a GitHub ({exc})"
        return base_resp

    if not isinstance(releases, list):
        return base_resp

    published = [r for r in releases if isinstance(r, dict) and not r.get("draft")]
    if not published:
        return base_resp

    best = max(published, key=lambda r: _parse_semver(str(r.get("tag_name", ""))))
    latest_tag = str(best.get("tag_name", "")).lstrip("vV") or current
    update_available = _parse_semver(latest_tag) > _parse_semver(current)
    asset = _select_platform_asset(best.get("assets") or [])

    return {
        "current_version": current,
        "latest_version": latest_tag,
        "update_available": update_available,
        "release_url": str(best.get("html_url") or f"{REPO_URL}/releases"),
        "release_name": str(best.get("name") or f"v{latest_tag}"),
        "release_notes": str(best.get("body") or ""),
        "asset_name": str(asset.get("name", "")) if asset else "",
        "asset_url": str(asset.get("browser_download_url", "")) if asset else "",
        "asset_size": int(asset.get("size", 0) or 0) if asset else 0,
        "is_frozen": is_frozen,
        "repo_url": REPO_URL,
        "error": "",
    }


def _download_file(url: str, dest: pathlib.Path, user_agent: str) -> None:
    part = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(req, timeout=120) as resp:
        with open(part, "wb") as fh:
            while True:
                chunk = resp.read(262_144)
                if not chunk:
                    break
                fh.write(chunk)
    part.replace(dest)


def install_latest_update() -> dict[str, Any]:
    """Download the latest release binary (or git pull if running from source) and restart."""
    info = check_for_updates()
    if info.get("error"):
        raise RuntimeError(info["error"])
    if not info.get("update_available"):
        return {
            "ok": True,
            "restarting": False,
            "message": f"Ya estás usando la última versión (v{info['current_version']}).",
        }

    if not getattr(sys, "frozen", False):
        if (ROOT_DIR / ".git").exists():
            proc = subprocess.run(
                ["git", "pull", "--ff-only"],
                cwd=str(ROOT_DIR),
                capture_output=True,
                text=True,
                timeout=30,
            )
            if proc.returncode != 0:
                raise RuntimeError(proc.stderr.strip() or "No se pudo ejecutar git pull.")
            return {
                "ok": True,
                "restarting": False,
                "message": "Código actualizado con git pull. Reiniciá TTT para aplicar la nueva versión.",
            }
        raise RuntimeError("Actualizá manualmente desde GitHub Releases.")

    asset_url = info.get("asset_url") or ""
    if not asset_url:
        raise RuntimeError(
            f"La versión v{info['latest_version']} todavía no tiene un binario adjunto para {platform.system()}."
        )

    exe_path = pathlib.Path(sys.executable).resolve()
    new_path = exe_path.with_name(exe_path.name + ".new")
    _download_file(asset_url, new_path, f"ThiefTaffinTraductor/{info['current_version']}")

    if platform.system() == "Windows":
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        bat_path = DATA_DIR / "_ttt_update.bat"
        bat_content = (
            "@echo off\r\n"
            "ping 127.0.0.1 -n 3 > nul\r\n"
            f'move /Y "{new_path}" "{exe_path}" > nul\r\n'
            f'start "" "{exe_path}"\r\n'
            'del "%~f0"\r\n'
        )
        bat_path.write_bytes(bat_content.encode("utf-8"))
        flags = (
            getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        )
        subprocess.Popen(["cmd", "/c", str(bat_path)], creationflags=flags)
        threading.Timer(0.8, os._exit, args=[0]).start()
        return {
            "ok": True,
            "restarting": True,
            "latest_version": info["latest_version"],
            "message": f"Descargada v{info['latest_version']}. Reiniciando TTT.exe...",
        }

    # Linux / macOS: atomic replace + relaunch
    os.chmod(new_path, os.stat(new_path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    new_path.replace(exe_path)

    def _reexec() -> None:
        os.execv(str(exe_path), [str(exe_path), *sys.argv[1:]])

    threading.Timer(0.8, _reexec).start()
    return {
        "ok": True,
        "restarting": True,
        "latest_version": info["latest_version"],
        "message": f"Descargada v{info['latest_version']}. Reiniciando TTT...",
    }
