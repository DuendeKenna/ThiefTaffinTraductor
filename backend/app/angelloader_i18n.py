"""
AngelLoader UI Localization Manager (`Data/Languages/Spanish.ini`).

Features:
- Detects differences when AngelLoader updates: compares user's installed
  `English.ini` against both `<AngelLoader>/Data/Languages/Spanish.ini` and our
  reference `English.ref.ini` to flag `missing` (new keys) and `changed` (English
  source modified between versions).
- Downloads the latest community/official `Spanish.ini` from the TTT GitHub
  repository (with offline fallback to the copy bundled inside `TTT.exe`).
- Separates regular users (save directly into their local AngelLoader installation
  or export `Spanish.ini` for sharing) from repo maintainers (save back into the
  git checkout `angelloader/Spanish.ini` + `angelloader/English.ref.ini`).
"""

from __future__ import annotations

import json
import pathlib
import re
import urllib.request
from typing import Any

from .db import BUNDLE_DIR, ROOT_DIR, get_settings, resolve_angelloader_dir
from .local_models import translate_text_snippet

REPO_RAW_SPANISH_URL = (
    "https://raw.githubusercontent.com/DuendeKenna/ThiefTaffinTraductor-/main/angelloader/Spanish.ini"
)
REPO_RAW_ENGLISH_REF_URL = (
    "https://raw.githubusercontent.com/DuendeKenna/ThiefTaffinTraductor-/main/angelloader/English.ref.ini"
)


def _is_maintainer_repo() -> bool:
    return (ROOT_DIR / ".git").exists() and (ROOT_DIR / "angelloader").exists()


def _find_bundled_al_file(filename: str) -> pathlib.Path | None:
    for base in (ROOT_DIR / "angelloader", BUNDLE_DIR / "angelloader"):
        p = base / filename
        if p.is_file():
            return p
    return None


def _read_utf8_text(path: pathlib.Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def parse_al_ini(text: str) -> tuple[list[tuple[str, str, str]], dict[tuple[str, str], str]]:
    """
    Parse an AngelLoader language `.ini` preserving exact leading/trailing spaces on values.
    Returns `(ordered_entries, lookup_map)`.
    """
    ordered: list[tuple[str, str, str]] = []
    lookup: dict[tuple[str, str], str] = {}
    section = ""
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        stripped = line.strip()
        if not stripped or stripped.startswith(";"):
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1].strip()
            continue
        if "=" in line:
            key, val = line.split("=", 1)
            k = key.strip()
            ordered.append((section, k, val))
            lookup[(section, k)] = val
    return ordered, lookup


def serialize_al_ini(template_text: str, translations: dict[tuple[str, str], str]) -> str:
    """Serialize translations following `template_text` structure with Windows CRLF line endings."""
    out_lines: list[str] = []
    section = ""
    for line in template_text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        stripped = line.strip()
        if not stripped or stripped.startswith(";"):
            out_lines.append(line)
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1].strip()
            out_lines.append(line)
            continue
        if "=" in line:
            key, orig_val = line.split("=", 1)
            k = key.strip()
            new_val = translations.get((section, k), orig_val)
            if new_val == "":
                new_val = orig_val
            out_lines.append(f"{k}={new_val}")
        else:
            out_lines.append(line)
    # Trim extra trailing blank if split added one, then normalize to CRLF
    return "\r\n".join(out_lines)


def get_angelloader_i18n_state() -> dict[str, Any]:
    """Load installed AngelLoader `English.ini`, user's `Spanish.ini`, and `English.ref.ini` diff."""
    settings = get_settings()
    al_dir = resolve_angelloader_dir(settings)
    is_maintainer = _is_maintainer_repo()

    if not al_dir:
        return {
            "angelloader_found": False,
            "angelloader_dir": "",
            "english_path": "",
            "spanish_path": "",
            "spanish_exists": False,
            "is_maintainer_repo": is_maintainer,
            "counts": {"total": 0, "translated": 0, "missing": 0, "changed": 0, "obsolete": 0},
            "sections": [],
            "entries": [],
        }

    lang_dir = al_dir / "Data" / "Languages"
    english_path = lang_dir / "English.ini"
    spanish_path = lang_dir / "Spanish.ini"

    if not english_path.is_file():
        bundled_en = _find_bundled_al_file("English.ref.ini")
        if not bundled_en:
            return {
                "angelloader_found": True,
                "angelloader_dir": str(al_dir),
                "english_path": str(english_path),
                "spanish_path": str(spanish_path),
                "spanish_exists": spanish_path.is_file(),
                "is_maintainer_repo": is_maintainer,
                "counts": {"total": 0, "translated": 0, "missing": 0, "changed": 0, "obsolete": 0},
                "sections": [],
                "entries": [],
            }
        english_text = _read_utf8_text(bundled_en)
    else:
        english_text = _read_utf8_text(english_path)

    en_ordered, en_map = parse_al_ini(english_text)

    sp_map: dict[tuple[str, str], str] = {}
    if spanish_path.is_file():
        _, sp_map = parse_al_ini(_read_utf8_text(spanish_path))

    ref_map: dict[tuple[str, str], str] = {}
    ref_path = _find_bundled_al_file("English.ref.ini")
    if ref_path:
        _, ref_map = parse_al_ini(_read_utf8_text(ref_path))

    entries: list[dict[str, Any]] = []
    sections: list[str] = []
    seen_sections: set[str] = set()
    translated_cnt = 0
    missing_cnt = 0
    changed_cnt = 0

    for sec, key, val_en in en_ordered:
        if sec not in seen_sections:
            seen_sections.add(sec)
            sections.append(sec)

        val_es = sp_map.get((sec, key), "")
        ref_en = ref_map.get((sec, key))

        if val_en and not val_es:
            status = "missing"
            missing_cnt += 1
        elif ref_en is not None and ref_en != val_en:
            status = "changed"
            changed_cnt += 1
        else:
            status = "ok"
            translated_cnt += 1

        entries.append(
            {
                "section": sec,
                "key": key,
                "text_en": val_en,
                "ref_en": ref_en if ref_en is not None else val_en,
                "text_es": val_es,
                "status": status,
            }
        )

    obsolete_cnt = sum(1 for k in sp_map if k not in en_map)

    return {
        "angelloader_found": True,
        "angelloader_dir": str(al_dir),
        "english_path": str(english_path),
        "spanish_path": str(spanish_path),
        "spanish_exists": spanish_path.is_file(),
        "is_maintainer_repo": is_maintainer,
        "counts": {
            "total": len(entries),
            "translated": translated_cnt,
            "missing": missing_cnt,
            "changed": changed_cnt,
            "obsolete": obsolete_cnt,
        },
        "sections": sections,
        "entries": entries,
    }


def download_repo_spanish_ini() -> dict[str, Any]:
    """Download latest `Spanish.ini` from GitHub repo (or bundled fallback) into user's AngelLoader."""
    settings = get_settings()
    al_dir = resolve_angelloader_dir(settings)
    if not al_dir:
        raise ValueError("No se encontró la carpeta de AngelLoader. Configurala primero en Config.")

    lang_dir = al_dir / "Data" / "Languages"
    lang_dir.mkdir(parents=True, exist_ok=True)
    dst_sp = lang_dir / "Spanish.ini"

    source = "github"
    content_bytes: bytes | None = None
    try:
        req = urllib.request.Request(
            REPO_RAW_SPANISH_URL,
            headers={"User-Agent": "ThiefTaffinTraductor/1.0"},
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            raw_txt = resp.read().decode("utf-8", errors="replace")
            if "[Meta]" in raw_txt and "TranslatedLanguageName=" in raw_txt:
                crlf = raw_txt.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
                content_bytes = crlf.encode("utf-8")
    except Exception:
        content_bytes = None

    if content_bytes is None:
        bundled = _find_bundled_al_file("Spanish.ini")
        if not bundled:
            raise RuntimeError("No se pudo descargar de GitHub ni encontrar el Spanish.ini incluido.")
        raw_txt = _read_utf8_text(bundled)
        crlf = raw_txt.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
        content_bytes = crlf.encode("utf-8")
        source = "bundled"

    # Also update English.ref.ini from GitHub if online and writable in repo
    dst_sp.write_bytes(content_bytes)
    state = get_angelloader_i18n_state()
    state["download_source"] = source
    return state


def save_angelloader_spanish_ini(entries: list[dict[str, Any]], target: str = "user") -> dict[str, Any]:
    """
    Save edited translations:
    - `target == 'user'`: writes `<AngelLoader>/Data/Languages/Spanish.ini`.
    - `target == 'repo'`: (maintainer checkout only) updates `angelloader/Spanish.ini` + `angelloader/English.ref.ini`.
    - `target == 'export'`: returns serialized `ini_text` without modifying disk.
    """
    settings = get_settings()
    al_dir = resolve_angelloader_dir(settings)
    if not al_dir:
        raise ValueError("No se encontró la carpeta de AngelLoader.")

    en_path = al_dir / "Data" / "Languages" / "English.ini"
    if en_path.is_file():
        template_text = _read_utf8_text(en_path)
    else:
        bundled_en = _find_bundled_al_file("English.ref.ini")
        if not bundled_en:
            raise ValueError("No se encontró English.ini de referencia.")
        template_text = _read_utf8_text(bundled_en)

    translations: dict[tuple[str, str], str] = {}
    for e in entries:
        sec = str(e.get("section", "")).strip()
        key = str(e.get("key", "")).strip()
        val = str(e.get("text_es", ""))
        if key:
            translations[(sec, key)] = val

    serialized = serialize_al_ini(template_text, translations)

    if target == "export":
        return {"ok": True, "filename": "Spanish.ini", "ini_text": serialized}

    if target == "repo":
        if not _is_maintainer_repo():
            raise PermissionError("Esta acción solo está disponible dentro del repositorio git de TTT.")
        repo_dir = ROOT_DIR / "angelloader"
        repo_sp = repo_dir / "Spanish.ini"
        repo_ref = repo_dir / "English.ref.ini"
        repo_sp.write_bytes(serialized.encode("utf-8"))
        ref_crlf = template_text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
        repo_ref.write_bytes(ref_crlf.encode("utf-8"))
        # Also sync local user AngelLoader folder
        dst_sp = al_dir / "Data" / "Languages" / "Spanish.ini"
        dst_sp.parent.mkdir(parents=True, exist_ok=True)
        dst_sp.write_bytes(serialized.encode("utf-8"))
        return {"ok": True, "saved_path": str(repo_sp), "target": "repo"}

    dst_sp = al_dir / "Data" / "Languages" / "Spanish.ini"
    dst_sp.parent.mkdir(parents=True, exist_ok=True)
    dst_sp.write_bytes(serialized.encode("utf-8"))
    return {"ok": True, "saved_path": str(dst_sp), "target": "user"}


def translate_angelloader_entries(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Translate missing or changed AngelLoader UI entries preserving leading/trailing whitespace and $TITLE$."""
    if not items:
        return {"translated": [], "model_used": ""}

    # Translate in batches of 15 lines preserving exact leading/trailing spaces
    out: list[dict[str, Any]] = []
    model_used = ""
    CHUNK = 15
    for i in range(0, len(items), CHUNK):
        chunk = items[i : i + CHUNK]
        lines_payload: list[str] = []
        ws_meta: list[tuple[str, str, str, str]] = []
        for idx, it in enumerate(chunk):
            sec = str(it.get("section", ""))
            key = str(it.get("key", ""))
            raw_en = str(it.get("text_en", ""))
            lead = raw_en[: len(raw_en) - len(raw_en.lstrip(" "))]
            trail = raw_en[len(raw_en.rstrip(" ")) :]
            core = raw_en.strip()
            ws_meta.append((sec, key, lead, trail))
            lines_payload.append(f"[{idx}] {core}")

        prompt_block = (
            "Traducí cada línea de interfaz de software (AngelLoader, gestor de misiones de Thief) "
            "manteniendo el prefijo [N] al inicio de cada línea y sin traducir tokens como $TITLE$:\n"
            + "\n".join(lines_payload)
        )
        res = translate_text_snippet(prompt_block)
        model_used = res.get("model_used", "")
        parsed_map: dict[int, str] = {}
        for ln in res.get("translated", "").splitlines():
            m = re.match(r"^\[(\d+)\]\s*(.*)$", ln.strip())
            if m:
                parsed_map[int(m.group(1))] = m.group(2)

        for idx, (sec, key, lead, trail) in enumerate(ws_meta):
            tr_core = parsed_map.get(idx)
            if tr_core is None:
                # Single fallback if model skipped index formatting
                single_res = translate_text_snippet(str(chunk[idx].get("text_en", "")).strip() or "OK")
                tr_core = single_res.get("translated", "").strip()
            out.append({"section": sec, "key": key, "text_es": f"{lead}{tr_core.strip()}{trail}"})

    return {"translated": out, "model_used": model_used}
