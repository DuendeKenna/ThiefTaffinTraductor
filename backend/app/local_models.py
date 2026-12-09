"""
Offline / Free Local Translation Model Manager & Engines (Option C — Text Only).

Provides a Subtitle Edit-style model & language selector supporting:
1. Meta NLLB-200 (`nllb`): Fast local neural MT via `ctranslate2` (int8) + `sentencepiece` (200+ languages).
2. Local GGUF LLMs (`gguf`): Context/lore-aware local translation via `llama-server` (Vulkan GPU / CPU)
   with Qwen 2.5 3B Instruct or Google Gemma 3 4B Instruct.
"""

from __future__ import annotations

import atexit
import json
import os
import pathlib
import platform
import re
import shutil
import subprocess
import tarfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from typing import Any

from .db import (
    MODELS_DIR,
    get_conn,
    get_faction_registers,
    get_settings,
    get_style_guide_markdown,
    save_segment_variant,
    update_settings,
    utc_now_iso,
)
from .flores200 import FLORES_200_BY_CODE, FLORES_200_CATALOG
from .fm_manager import propagate_template_group
from .gemini_service import _gather_lore_and_memory_context
from .logger import log_error
from .replacements import apply_replacement_rules, list_replacement_rules

# ==============================================================================
# Language & Model Catalogs
# ==============================================================================

LANGUAGE_OPTIONS: list[dict[str, str]] = [
    {
        "code": "eng_Latn",
        "nllb_code": "eng_Latn",
        "label": "Inglés",
        "prompt": "English",
    },
    {
        "code": "spa_Latn_AR",
        "nllb_code": "spa_Latn",
        "label": "Español (Argentino / Rioplatense)",
        "prompt": "Rioplatense / Argentine Spanish (use voseo: vos, tenés, fijate, dale; natural Buenos Aires register)",
    },
    {
        "code": "spa_Latn",
        "nllb_code": "spa_Latn",
        "label": "Español (Neutro)",
        "prompt": "Neutral Latin American Spanish",
    },
    {
        "code": "por_Latn",
        "nllb_code": "por_Latn",
        "label": "Portugués",
        "prompt": "Portuguese",
    },
    {
        "code": "fra_Latn",
        "nllb_code": "fra_Latn",
        "label": "Francés",
        "prompt": "French",
    },
    {
        "code": "deu_Latn",
        "nllb_code": "deu_Latn",
        "label": "Alemán",
        "prompt": "German",
    },
    {
        "code": "ita_Latn",
        "nllb_code": "ita_Latn",
        "label": "Italiano",
        "prompt": "Italian",
    },
    {
        "code": "pol_Latn",
        "nllb_code": "pol_Latn",
        "label": "Polaco",
        "prompt": "Polish",
    },
    {
        "code": "rus_Cyrl",
        "nllb_code": "rus_Cyrl",
        "label": "Ruso",
        "prompt": "Russian",
    },
]

_LANG_BY_CODE = {item["code"]: item for item in LANGUAGE_OPTIONS}


def _read_custom_lang_codes(settings: dict[str, str] | None = None) -> list[str]:
    cfg = settings if settings is not None else get_settings()
    raw = (cfg.get("custom_languages") or "").strip()
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(x).strip() for x in parsed if str(x).strip() in FLORES_200_BY_CODE]
    except Exception:
        pass
    return []


def get_available_languages(settings: dict[str, str] | None = None) -> list[dict[str, str]]:
    """Return the 9 curated languages plus any Flores-200 languages added by the user."""
    out = [dict(item, is_default=True) for item in LANGUAGE_OPTIONS]
    seen = {item["code"] for item in LANGUAGE_OPTIONS}
    for code in _read_custom_lang_codes(settings):
        if code in seen:
            continue
        entry = FLORES_200_BY_CODE.get(code)
        if entry:
            out.append(dict(entry, is_default=False))
            seen.add(code)
    return out


def get_flores_catalog(settings: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Return the full +200 Flores-200 catalog marking which ones are already in the dropdown."""
    avail_codes = {item["code"] for item in get_available_languages(settings)}
    return [
        {**item, "added": item["code"] in avail_codes}
        for item in FLORES_200_CATALOG
    ]


def add_custom_language(code: str) -> list[dict[str, str]]:
    """Add a Flores-200 language code to the persisted user list and return updated available languages."""
    clean = (code or "").strip()
    if clean not in FLORES_200_BY_CODE:
        raise ValueError(f"Código de idioma desconocido: {code}")
    if clean not in _LANG_BY_CODE:
        codes = _read_custom_lang_codes()
        if clean not in codes:
            codes.append(clean)
            update_settings({"custom_languages": json.dumps(codes, ensure_ascii=False)})
    return get_available_languages()


def remove_custom_language(code: str) -> list[dict[str, str]]:
    """Remove a user-added language (default 9 cannot be removed)."""
    clean = (code or "").strip()
    codes = [c for c in _read_custom_lang_codes() if c != clean]
    update_settings({"custom_languages": json.dumps(codes, ensure_ascii=False)})
    return get_available_languages()


def get_language_entry(code: str, fallback: dict[str, str]) -> dict[str, str]:
    return _LANG_BY_CODE.get(code) or FLORES_200_BY_CODE.get(code) or fallback

MODEL_CATALOG: list[dict[str, Any]] = [
    {
        "id": "nllb-600m",
        "engine": "nllb",
        "name": "Meta NLLB-200 600M (Rápido, CPU)",
        "size_label": "~620 MB",
        "approx_bytes": 650_000_000,
        "description": "Motor liviano estilo Subtitle Edit en C++ (CTranslate2 int8). Traduce decenas de frases en segundos y soporta +200 idiomas sin GPU.",
        "hf_repo": "JustFrederik/nllb-200-distilled-600M-ct2-int8",
        "files": [
            "config.json",
            "model.bin",
            "sentencepiece.bpe.model",
            "shared_vocabulary.txt",
            "tokenizer_config.json",
        ],
    },
    {
        "id": "nllb-1.3b",
        "engine": "nllb",
        "name": "Meta NLLB-200 1.3B (Alta Precisión, CPU)",
        "size_label": "~1.3 GB",
        "approx_bytes": 1_380_000_000,
        "description": "Versión más grande de Meta NLLB-200 con mejor fluidez gramatical para pergaminos y diálogos largos.",
        "hf_repo": "JustFrederik/nllb-200-distilled-1.3B-ct2-int8",
        "files": [
            "config.json",
            "model.bin",
            "sentencepiece.bpe.model",
            "shared_vocabulary.txt",
            "tokenizer_config.json",
        ],
    },
    {
        "id": "qwen2.5-3b",
        "engine": "gguf",
        "name": "Qwen 2.5 3B Instruct (GGUF Q4_K_M — Estilo & Lore)",
        "size_label": "~1.9 GB (+motor Vulkan)",
        "approx_bytes": 2_050_000_000,
        "description": "LLM local en formato GGUF rápido en AMD Radeon (Vulkan) o CPU. Entiende glosario del lore y redacta voseo argentino natural.",
        "hf_repo": "bartowski/Qwen2.5-3B-Instruct-GGUF",
        "files": ["Qwen2.5-3B-Instruct-Q4_K_M.gguf"],
    },
    {
        "id": "gemma-3-4b",
        "engine": "gguf",
        "name": "Google Gemma 3 4B Instruct (GGUF Q4_K_M — Literario)",
        "size_label": "~2.5 GB (+motor Vulkan)",
        "approx_bytes": 2_650_000_000,
        "description": "Excelente calidad literaria offline de la familia Gemini/Gemma. Ideal para libros, diarios y estilo rioplatense fiel.",
        "hf_repo": "bartowski/google_gemma-3-4b-it-GGUF",
        "files": ["google_gemma-3-4b-it-Q4_K_M.gguf"],
    },
]

_MODEL_BY_ID = {m["id"]: m for m in MODEL_CATALOG}

# ==============================================================================
# Runtime Caches & Download State
# ==============================================================================

_download_lock = threading.Lock()
_download_jobs: dict[str, dict[str, Any]] = {}

_nllb_cache: dict[str, tuple[Any, Any]] = {}
_llama_proc: subprocess.Popen | None = None
_llama_loaded_model: str = ""
_llama_gpu_layers: int | None = None
_LLAMA_PORT = 18081


def _stop_llama_server() -> None:
    global _llama_proc, _llama_loaded_model, _llama_gpu_layers
    if _llama_proc is not None:
        try:
            _llama_proc.terminate()
            _llama_proc.wait(timeout=3)
        except Exception:
            try:
                _llama_proc.kill()
            except Exception:
                pass
        _llama_proc = None
        _llama_loaded_model = ""
        _llama_gpu_layers = None


atexit.register(_stop_llama_server)


def _model_dir(model_id: str) -> pathlib.Path:
    return MODELS_DIR / model_id


def _llama_runtime_dir() -> pathlib.Path:
    return MODELS_DIR / "llama_runtime"


def _find_llama_server_bin() -> pathlib.Path | None:
    exe_name = "llama-server.exe" if platform.system() == "Windows" else "llama-server"
    rdir = _llama_runtime_dir()
    if rdir.exists():
        for p in rdir.rglob(exe_name):
            if p.is_file():
                return p
    sys_bin = shutil.which("llama-server")
    return pathlib.Path(sys_bin) if sys_bin else None


def _is_model_installed(model_meta: dict[str, Any]) -> tuple[bool, int]:
    mdir = _model_dir(model_meta["id"])
    if not mdir.exists():
        return False, 0
    total_bytes = 0
    for fname in model_meta["files"]:
        fp = mdir / fname
        if not fp.exists() or fp.stat().st_size == 0:
            return False, 0
        total_bytes += fp.stat().st_size
    if model_meta["engine"] == "gguf" and not _find_llama_server_bin():
        return False, total_bytes
    return True, total_bytes


def get_models_catalog_state() -> dict[str, Any]:
    """Return all catalog models with live installation & download progress state + languages."""
    settings = get_settings()
    with _download_lock:
        jobs_snap = {k: dict(v) for k, v in _download_jobs.items()}

    items: list[dict[str, Any]] = []
    for m in MODEL_CATALOG:
        installed, disk_bytes = _is_model_installed(m)
        job = jobs_snap.get(m["id"])
        items.append(
            {
                "id": m["id"],
                "engine": m["engine"],
                "name": m["name"],
                "size_label": m["size_label"],
                "description": m["description"],
                "installed": installed,
                "disk_bytes": disk_bytes,
                "active": (
                    settings.get("translation_engine") == m["engine"]
                    and settings.get("local_model_id") == m["id"]
                ),
                "download": job,
            }
        )

    return {
        "models_dir": str(MODELS_DIR),
        "llama_runtime_installed": _find_llama_server_bin() is not None,
        "translation_engine": settings.get("translation_engine", "gemini"),
        "local_model_id": settings.get("local_model_id", "nllb-600m"),
        "source_lang": settings.get("source_lang", "eng_Latn"),
        "target_lang": settings.get("target_lang", "spa_Latn_AR"),
        "languages": get_available_languages(settings),
        "models": items,
    }


def _stream_download_file(url: str, dest: pathlib.Path, progress_cb) -> int:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "ThiefTaffinTraductor/1.0"})
    downloaded = 0
    with urllib.request.urlopen(req, timeout=60) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        with open(part, "wb") as fh:
            while True:
                chunk = resp.read(262_144)
                if not chunk:
                    break
                fh.write(chunk)
                downloaded += len(chunk)
                progress_cb(downloaded, total)
    part.replace(dest)
    return downloaded


def _ensure_llama_runtime_downloaded(model_id: str) -> None:
    if _find_llama_server_bin():
        return
    with _download_lock:
        _download_jobs[model_id]["current_file"] = "Motor llama.cpp (Vulkan/CPU)..."

    req = urllib.request.Request(
        "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=8",
        headers={"User-Agent": "ThiefTaffinTraductor/1.0"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        releases = json.loads(resp.read().decode("utf-8", errors="replace"))

    sys_name = platform.system()
    if sys_name == "Windows":
        patterns = [r"bin-win-vulkan-x64\.zip$", r"bin-win-cpu-x64\.zip$"]
    elif sys_name == "Darwin":
        patterns = [r"bin-macos-arm64\.tar\.gz$", r"bin-macos-x64\.tar\.gz$"]
    else:
        patterns = [r"bin-ubuntu-vulkan-x64\.tar\.gz$", r"bin-ubuntu-x64\.tar\.gz$"]

    chosen_asset = None
    for pat in patterns:
        rx = re.compile(pat, re.IGNORECASE)
        for rel in releases:
            for asset in rel.get("assets", []):
                if rx.search(asset.get("name", "")):
                    chosen_asset = asset
                    break
            if chosen_asset:
                break
        if chosen_asset:
            break

    if not chosen_asset:
        raise RuntimeError(f"No se encontró binario precompilado de llama.cpp para {sys_name}.")

    rdir = _llama_runtime_dir()
    rdir.mkdir(parents=True, exist_ok=True)
    archive_path = rdir / chosen_asset["name"]
    asset_size = int(chosen_asset.get("size") or 0)

    def _cb(done: int, total: int) -> None:
        t = total or asset_size or 1
        with _download_lock:
            _download_jobs[model_id]["downloaded_bytes"] = done
            _download_jobs[model_id]["total_bytes"] = t
            _download_jobs[model_id]["percent"] = min(99, int((done / t) * 100))

    _stream_download_file(chosen_asset["browser_download_url"], archive_path, _cb)

    if archive_path.suffix.lower() == ".zip":
        with zipfile.ZipFile(archive_path, "r") as zf:
            zf.extractall(rdir)
    else:
        with tarfile.open(archive_path, "r:gz") as tf:
            tf.extractall(rdir)
    try:
        archive_path.unlink()
    except OSError:
        pass


def start_model_download(model_id: str) -> dict[str, Any]:
    meta = _MODEL_BY_ID.get(model_id)
    if not meta:
        raise ValueError(f"Modelo desconocido: {model_id}")

    with _download_lock:
        cur = _download_jobs.get(model_id)
        if cur and cur.get("status") == "downloading":
            return {"ok": True, "already_running": True}
        _download_jobs[model_id] = {
            "status": "downloading",
            "percent": 0,
            "downloaded_bytes": 0,
            "total_bytes": meta["approx_bytes"],
            "current_file": "Preparando descarga...",
            "error": "",
        }

    def _worker() -> None:
        try:
            if meta["engine"] == "gguf":
                _ensure_llama_runtime_downloaded(model_id)

            mdir = _model_dir(model_id)
            mdir.mkdir(parents=True, exist_ok=True)
            repo = meta["hf_repo"]
            files = meta["files"]
            # Download files sequentially tracking cumulative bytes
            cum_done = 0
            approx_total = meta["approx_bytes"]

            for fname in files:
                dest = mdir / fname
                if dest.exists() and dest.stat().st_size > 0:
                    cum_done += dest.stat().st_size
                    continue

                with _download_lock:
                    _download_jobs[model_id]["current_file"] = fname

                url = f"https://huggingface.co/{repo}/resolve/main/{fname}"

                def _cb(file_done: int, file_total: int) -> None:
                    est_total = max(approx_total, cum_done + (file_total or 0), 1)
                    cur_bytes = cum_done + file_done
                    with _download_lock:
                        _download_jobs[model_id]["downloaded_bytes"] = cur_bytes
                        _download_jobs[model_id]["total_bytes"] = est_total
                        _download_jobs[model_id]["percent"] = min(99, int((cur_bytes / est_total) * 100))

                got = _stream_download_file(url, dest, _cb)
                cum_done += got

            with _download_lock:
                _download_jobs[model_id] = {
                    "status": "done",
                    "percent": 100,
                    "downloaded_bytes": cum_done,
                    "total_bytes": cum_done,
                    "current_file": "",
                    "error": "",
                }
        except Exception as exc:
            log_error("start_model_download", exc, {"model_id": model_id})
            with _download_lock:
                _download_jobs[model_id]["status"] = "error"
                _download_jobs[model_id]["error"] = str(exc)

    threading.Thread(target=_worker, daemon=True).start()
    return {"ok": True, "started": True}


def delete_local_model(model_id: str) -> dict[str, Any]:
    meta = _MODEL_BY_ID.get(model_id)
    if not meta:
        raise ValueError(f"Modelo desconocido: {model_id}")
    if _llama_loaded_model == model_id:
        _stop_llama_server()
    _nllb_cache.pop(model_id, None)
    mdir = _model_dir(model_id)
    if mdir.exists():
        shutil.rmtree(mdir, ignore_errors=True)
    with _download_lock:
        _download_jobs.pop(model_id, None)
    return {"ok": True}


# ==============================================================================
# Shared Segment Selection & Lore Post-Processing
# ==============================================================================


def _fetch_pending_for_local(
    conn, project_id: int, segment_ids: list[int] | None, category: str, only_pending: bool, max_segments: int
) -> list[dict]:
    sql = "SELECT * FROM segments WHERE project_id = ? AND is_active_mission = 1"
    params: list[Any] = [project_id]
    if segment_ids:
        placeholders = ",".join("?" for _ in segment_ids)
        sql = f"SELECT * FROM segments WHERE project_id = ? AND id IN ({placeholders})"
        params = [project_id, *segment_ids]
    else:
        if category:
            sql += " AND category = ?"
            params.append(category)
        if only_pending:
            sql += " AND status = 'pending'"
        sql += " ORDER BY CASE category WHEN 'titles' THEN 1 WHEN 'goals' THEN 2 WHEN 'books' THEN 3 WHEN 'objects' THEN 4 ELSE 5 END, file_rel_path, entry_index"
        sql += f" LIMIT {int(max_segments)}"

    rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    seen_templates: set[str] = set()
    filtered: list[dict] = []
    for r in rows:
        tg = r["template_group"]
        if tg:
            if tg in seen_templates:
                continue
            seen_templates.add(tg)
        filtered.append(r)
    return filtered


def _apply_glossary_review_flags(conn, source_en: str, target_es: str) -> list[dict[str, Any]]:
    flags: list[dict[str, Any]] = []
    low = source_en.lower()
    rows = conn.execute(
        "SELECT term_en, term_es, alternatives_json, notes FROM glossary_terms WHERE status = 'review_default'"
    ).fetchall()
    for r in rows:
        if r["term_en"].lower() in low:
            flags.append(
                {
                    "term_en": r["term_en"],
                    "term_es": r["term_es"] or target_es,
                    "alternatives": json.loads(r["alternatives_json"] or "[]"),
                    "reason": r["notes"] or "Término del lore marcado A VER",
                    "resolved": False,
                }
            )
    return flags


# ==============================================================================
# Engine 1: Meta NLLB-200 via CTranslate2 (CPU int8)
# ==============================================================================


def _get_nllb_runner(model_id: str):
    if model_id in _nllb_cache:
        return _nllb_cache[model_id]
    import ctranslate2
    import sentencepiece as spm

    meta = _MODEL_BY_ID.get(model_id)
    if not meta or meta["engine"] != "nllb":
        raise ValueError(f"Modelo NLLB inválido: {model_id}")
    installed, _ = _is_model_installed(meta)
    if not installed:
        raise RuntimeError(f"El modelo '{meta['name']}' no está descargado todavía. Bajalo en Config → Traducción Local.")

    mdir = _model_dir(model_id)
    sp = spm.SentencePieceProcessor()
    sp.load(str(mdir / "sentencepiece.bpe.model"))
    threads = max(2, min(8, (os.cpu_count() or 4)))
    translator = ctranslate2.Translator(
        str(mdir),
        device="cpu",
        compute_type="int8",
        intra_threads=threads,
    )
    _nllb_cache[model_id] = (translator, sp)
    return translator, sp


def translate_segments_nllb(
    project_id: int,
    segment_ids: list[int] | None = None,
    category: str = "",
    only_pending: bool = True,
    max_segments: int = 60,
    model_id: str = "nllb-600m",
    source_lang: str = "eng_Latn",
    target_lang: str = "spa_Latn_AR",
) -> dict[str, Any]:
    """Translate segments offline with Meta NLLB-200 (CTranslate2 int8) preserving line breaks and Lore rules."""
    translator, sp = _get_nllb_runner(model_id)
    src_nllb = get_language_entry(source_lang, LANGUAGE_OPTIONS[0])["nllb_code"]
    tgt_nllb = get_language_entry(target_lang, LANGUAGE_OPTIONS[1])["nllb_code"]

    conn = get_conn()
    try:
        rows = _fetch_pending_for_local(conn, project_id, segment_ids, category, only_pending, max_segments)
        if not rows:
            return {"translated_count": 0, "propagated_templates": 0, "needs_review_count": 0, "model_used": f"nllb/{model_id}"}

        # Translate line-by-line so Dark Engine parchment line breaks (`\n`) remain intact
        line_refs: list[tuple[int, int]] = []
        raw_lines: list[str] = []
        seg_lines_map: dict[int, list[str]] = {}
        for s in rows:
            lines = (s["source_en"] or "").split("\n")
            seg_lines_map[s["id"]] = list(lines)
            for l_idx, txt in enumerate(lines):
                if txt.strip():
                    line_refs.append((s["id"], l_idx))
                    raw_lines.append(txt.strip())

        if raw_lines:
            tokenized = [[src_nllb] + sp.encode_as_pieces(t) + ["</s>"] for t in raw_lines]
            target_prefix = [[tgt_nllb]] * len(tokenized)
            results = translator.translate_batch(
                tokenized,
                batch_type="tokens",
                max_batch_size=1024,
                beam_size=2,
                target_prefix=target_prefix,
            )
            for (seg_id, l_idx), res in zip(line_refs, results):
                toks = res.hypotheses[0]
                if toks and toks[0] == tgt_nllb:
                    toks = toks[1:]
                decoded = sp.decode(toks).strip()
                seg_lines_map[seg_id][l_idx] = decoded

        active_replacements = list_replacement_rules(conn=conn, only_enabled=True)
        now = utc_now_iso()
        total_translated = 0
        total_propagated = 0
        total_review = 0

        for s in rows:
            joined = "\n".join(seg_lines_map[s["id"]])
            tuned_es = apply_replacement_rules(joined, rules=active_replacements, category=s["category"])
            flags = _apply_glossary_review_flags(conn, s["source_en"], tuned_es)
            has_review = 1 if flags else 0
            new_status = "needs_review" if has_review else "ai_draft"
            flags_json = json.dumps(flags, ensure_ascii=False)

            save_segment_variant(
                conn,
                s["id"],
                f"nllb/{model_id}",
                tuned_es,
                preserve_previous=s["target_es"],
            )
            conn.execute(
                """
                UPDATE segments
                SET ai_draft_es = ?, target_es = ?, status = ?, needs_review = ?,
                    review_flags_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (tuned_es, tuned_es, new_status, has_review, flags_json, now, s["id"]),
            )
            total_translated += 1
            if has_review:
                total_review += 1
            if s["template_group"]:
                total_propagated += propagate_template_group(
                    conn=conn,
                    project_id=project_id,
                    donor_segment_id=s["id"],
                    template_group=s["template_group"],
                    donor_target_es=tuned_es,
                    donor_status=new_status,
                    donor_needs_review=has_review,
                    donor_flags_json=flags_json,
                )

        conn.commit()
        return {
            "translated_count": total_translated,
            "propagated_templates": total_propagated,
            "needs_review_count": total_review,
            "model_used": f"nllb/{model_id}",
        }
    finally:
        conn.close()


# ==============================================================================
# Engine 2: Local GGUF LLMs via llama-server (Vulkan AMD / CPU)
# ==============================================================================


def _ensure_llama_server_running(model_id: str, force_cpu: bool = False) -> None:
    global _llama_proc, _llama_loaded_model, _llama_gpu_layers
    meta = _MODEL_BY_ID.get(model_id)
    if not meta or meta["engine"] != "gguf":
        raise ValueError(f"Modelo GGUF inválido: {model_id}")
    installed, _ = _is_model_installed(meta)
    if not installed:
        raise RuntimeError(f"El modelo '{meta['name']}' (o llama.cpp) no está descargado todavía. Bajalo en Config → Traducción Local.")

    if (
        _llama_proc is not None
        and _llama_proc.poll() is None
        and _llama_loaded_model == model_id
        and (not force_cpu or _llama_gpu_layers == 0)
    ):
        return

    _stop_llama_server()
    # Ensure no stale llama-server from a previous TTT run holds port 18081
    if platform.system() == "Windows":
        try:
            subprocess.run(
                ["taskkill", "/F", "/IM", "llama-server.exe"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
            )
        except Exception:
            pass

    bin_path = _find_llama_server_bin()
    if not bin_path:
        raise RuntimeError("No se encontró llama-server. Re-descargá el modelo GGUF desde Config.")
    gguf_path = _model_dir(model_id) / meta["files"][0]
    threads = str(max(2, (os.cpu_count() or 4) - 1))

    # Partial offload (16 layers) stays safely within 2 GB integrated VRAM; falls back to CPU (0)
    ngl_candidates = (0,) if force_cpu else (16, 0)
    for ngl in ngl_candidates:
        cmd = [
            str(bin_path),
            "--model",
            str(gguf_path),
            "--host",
            "127.0.0.1",
            "--port",
            str(_LLAMA_PORT),
            "--ctx-size",
            "3072",
            "--threads",
            threads,
            "--n-gpu-layers",
            str(ngl),
        ]
        _llama_proc = subprocess.Popen(
            cmd,
            cwd=str(bin_path.parent),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        # Wait up to 45s for model to finish loading
        for _ in range(90):
            if _llama_proc.poll() is not None:
                break
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{_LLAMA_PORT}/health", timeout=1) as r:
                    if r.status == 200:
                        _llama_loaded_model = model_id
                        _llama_gpu_layers = ngl
                        return
            except Exception:
                pass
            time.sleep(0.5)
        _stop_llama_server()

    raise RuntimeError(f"No se pudo iniciar llama-server para {model_id}.")


def _call_llama_chat(
    system_prompt: str,
    user_prompt: str,
    max_tokens: int = 1536,
    model_id: str = "",
) -> str:
    combined = f"{system_prompt.strip()}\n\n{user_prompt.strip()}" if system_prompt.strip() else user_prompt
    payload = json.dumps(
        {
            "messages": [{"role": "user", "content": combined}],
            "temperature": 0.25,
            "max_tokens": max_tokens,
        }
    ).encode("utf-8")

    for attempt in range(2):
        req = urllib.request.Request(
            f"http://127.0.0.1:{_LLAMA_PORT}/v1/chat/completions",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            return (data["choices"][0]["message"]["content"] or "").strip()
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            # If Vulkan/GPU offload caused a 500 OOM/driver error, retry once in pure CPU mode
            if attempt == 0 and e.code >= 500 and _llama_gpu_layers != 0 and model_id:
                _ensure_llama_server_running(model_id, force_cpu=True)
                continue
            raise RuntimeError(f"llama-server HTTP {e.code}: {err_body[:320] or e.reason}") from e
    raise RuntimeError("llama-server no respondió correctamente.")


def translate_segments_gguf(
    project_id: int,
    segment_ids: list[int] | None = None,
    category: str = "",
    only_pending: bool = True,
    max_segments: int = 60,
    model_id: str = "qwen2.5-3b",
    source_lang: str = "eng_Latn",
    target_lang: str = "spa_Latn_AR",
) -> dict[str, Any]:
    """Translate segments offline with local GGUF LLM (Qwen 2.5 / Gemma 3) using Style Guide + Lore Glossary."""
    _ensure_llama_server_running(model_id)
    src_label = get_language_entry(source_lang, LANGUAGE_OPTIONS[0])["prompt"]
    tgt_info = get_language_entry(target_lang, LANGUAGE_OPTIONS[1])
    tgt_label = tgt_info["prompt"]

    conn = get_conn()
    try:
        proj = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj:
            raise ValueError("Proyecto no encontrado.")

        rows = _fetch_pending_for_local(conn, project_id, segment_ids, category, only_pending, max_segments)
        if not rows:
            return {"translated_count": 0, "propagated_templates": 0, "needs_review_count": 0, "model_used": f"gguf/{model_id}"}

        style_guide = get_style_guide_markdown() if target_lang == "spa_Latn_AR" else ""
        registers = get_faction_registers()
        active_replacements = list_replacement_rules(conn=conn, only_enabled=True)
        now = utc_now_iso()

        total_translated = 0
        total_propagated = 0
        total_review = 0

        # Build adaptive sub-batches: max 3 segments AND max ~1100 source chars per call
        sub_batches: list[list[Any]] = []
        cur_sub: list[Any] = []
        cur_chars = 0
        for s in rows:
            s_len = len(s["source_en"] or "")
            if cur_sub and (len(cur_sub) >= 3 or cur_chars + s_len > 1100):
                sub_batches.append(cur_sub)
                cur_sub = []
                cur_chars = 0
            cur_sub.append(s)
            cur_chars += s_len
        if cur_sub:
            sub_batches.append(cur_sub)

        for batch in sub_batches:
            combined_en = "\n".join(s["source_en"] for s in batch)
            lore_ctx = _gather_lore_and_memory_context(conn, combined_en)

            items = [
                {
                    "segment_id": s["id"],
                    "category": s["category"],
                    "file": s["file_rel_path"],
                    "register": registers.get(s["register_hint"], registers["garrett"])["guidance"],
                    "source_text": s["source_en"],
                }
                for s in batch
            ]

            arg_rules = (
                "\nMANDATORY ARGENTINE/RIOPLATENSE RULES (unless register is hammerite_liturgical):\n"
                "- If source_text is ALREADY in Spain/neutral Spanish (e.g. 'Por aquí! Tiene una espada!'), "
                "DO NOT copy it verbatim: actively rewrite it into natural Argentine Spanish (e.g. '¡Por acá! ¡Tiene una espada!').\n"
                "- ALWAYS convert: aquí -> acá, allí -> allá/ahí, tú -> vos, contigo -> con vos, para/a/de ti -> para/a/de vos, "
                "tuteo verbs/imperatives (tienes->tenés, puedes->podés, quieres->querés, sabes->sabés, eres->sos, fíjate->fijate, "
                "encuentra->encontrá, date prisa->apurate, has visto->viste), vosotros -> ustedes, coger -> agarrar, coste -> costo, "
                "chaval -> pibe/muchacho, enfadado -> enojado.\n"
                if target_lang == "spa_Latn_AR"
                else ""
            )

            system_prompt = (
                f"You are an expert literary video game translator translating Thief: The Dark Project / Thief 2 "
                f"from {src_label} into {tgt_label}.\n"
                f"{style_guide[:700]}\n\n{lore_ctx[:700]}\n{arg_rules}\n"
                "STRICT OUTPUT FORMAT: Return ONLY a valid JSON array with one object per input item:\n"
                '[{"segment_id": 123, "target_text": "...", "needs_review": false}]\n'
                "Keep numeric codes intact and preserve line breaks (\\n) where appropriate."
            )
            user_prompt = json.dumps(items, ensure_ascii=False, indent=2)
            raw = _call_llama_chat(system_prompt, user_prompt, max_tokens=1536, model_id=model_id)

            # Extract JSON array cleanly even if wrapped in ```json fences
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.IGNORECASE | re.DOTALL)
            m_arr = re.search(r"\[.*\]", cleaned, re.DOTALL)
            if m_arr:
                cleaned = m_arr.group(0)
            parsed = json.loads(cleaned)
            by_id = {s["id"]: s for s in batch}

            for obj in parsed:
                sid = obj.get("segment_id")
                orig_seg = by_id.get(sid)
                if not orig_seg:
                    continue
                txt = (obj.get("target_text") or obj.get("target_es") or "").strip()
                if not txt:
                    continue
                tuned_es = apply_replacement_rules(txt, rules=active_replacements, category=orig_seg["category"])
                flags = _apply_glossary_review_flags(conn, orig_seg["source_en"], tuned_es)
                has_review = 1 if (obj.get("needs_review") or flags) else 0
                new_status = "needs_review" if has_review else "ai_draft"
                flags_json = json.dumps(flags, ensure_ascii=False)

                save_segment_variant(
                    conn,
                    sid,
                    f"gguf/{model_id}",
                    tuned_es,
                    preserve_previous=orig_seg["target_es"],
                )
                conn.execute(
                    """
                    UPDATE segments
                    SET ai_draft_es = ?, target_es = ?, status = ?, needs_review = ?,
                        review_flags_json = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (tuned_es, tuned_es, new_status, has_review, flags_json, now, sid),
                )
                total_translated += 1
                if has_review:
                    total_review += 1
                if orig_seg["template_group"]:
                    total_propagated += propagate_template_group(
                        conn=conn,
                        project_id=project_id,
                        donor_segment_id=sid,
                        template_group=orig_seg["template_group"],
                        donor_target_es=tuned_es,
                        donor_status=new_status,
                        donor_needs_review=has_review,
                        donor_flags_json=flags_json,
                    )

        conn.commit()
        return {
            "translated_count": total_translated,
            "propagated_templates": total_propagated,
            "needs_review_count": total_review,
            "model_used": f"gguf/{model_id}",
        }
    finally:
        conn.close()


def translate_text_snippet(text: str) -> dict[str, str]:
    """Translate an arbitrary text selection (e.g. FM readme description) with the active engine."""
    raw = text.strip()
    if not raw:
        raise ValueError("Seleccioná un fragmento de texto para traducir.")

    settings = get_settings()
    engine = (settings.get("translation_engine") or "gemini").strip().lower()
    model_id = (settings.get("local_model_id") or "nllb-600m").strip()
    source_lang = (settings.get("source_lang") or "eng_Latn").strip()
    target_lang = (settings.get("target_lang") or "spa_Latn_AR").strip()

    src_info = get_language_entry(source_lang, LANGUAGE_OPTIONS[0])
    tgt_info = get_language_entry(target_lang, LANGUAGE_OPTIONS[1])

    conn = get_conn()
    try:
        active_replacements = list_replacement_rules(conn=conn, only_enabled=True)
    finally:
        conn.close()

    if engine == "nllb":
        if model_id not in ("nllb-600m", "nllb-1.3b"):
            model_id = "nllb-600m"
        translator, sp = _get_nllb_runner(model_id)
        lines = raw.split("\n")
        non_empty_idx = [i for i, ln in enumerate(lines) if ln.strip()]
        if non_empty_idx:
            tokenized = [
                [src_info["nllb_code"]] + sp.encode(lines[i], out_type=str) + ["</s>"]
                for i in non_empty_idx
            ]
            res_list = translator.translate_batch(
                tokenized,
                target_prefix=[[tgt_info["nllb_code"]]] * len(tokenized),
                beam_size=2,
                max_decoding_length=384,
            )
            for idx_pos, tr_res in zip(non_empty_idx, res_list):
                hyp = tr_res.hypotheses[0]
                if hyp and hyp[0] == tgt_info["nllb_code"]:
                    hyp = hyp[1:]
                lines[idx_pos] = sp.decode(hyp).strip()
        out_text = apply_replacement_rules("\n".join(lines), active_replacements, "books")
        return {"translated": out_text, "model_used": f"nllb/{model_id}"}

    if engine == "gguf":
        if model_id not in ("qwen2.5-3b", "gemma-3-4b"):
            model_id = "qwen2.5-3b"
        _ensure_llama_server_running(model_id)
        sys_msg = (
            f"You are an expert literary translator for Thief Fan Missions. "
            f"Translate the user's text from {src_info['prompt']} to {tgt_info['prompt']}. "
            f"Preserve Thief proper nouns (Garrett, Hammerites, Keepers, Mechanists, Pagans, The City). "
            f"Preserve paragraph breaks. Return ONLY the translated text without commentary."
        )
        translated = _call_llama_chat(sys_msg, raw, max_tokens=2048, model_id=model_id).strip()
        out_text = apply_replacement_rules(translated, active_replacements, "books")
        return {"translated": out_text, "model_used": f"gguf/{model_id}"}

    # Default: Gemini API
    from google.genai import types
    from .gemini_service import _generate_with_retry, _get_client_and_model

    client, gem_model = _get_client_and_model()
    prompt = (
        f"Sos un traductor literario experto en el universo Thief (Dark Project / Metal Age).\n"
        f"Traducí el siguiente texto de {src_info['prompt']} a {tgt_info['prompt']}.\n"
        f"Mantené los nombres propios del lore de Thief (Garrett, Keepers, Hammerites, Pagans, Mechanists, The City).\n"
        f"Respetá los saltos de línea y devolvé ÚNICAMENTE el texto traducido, sin explicaciones ni comillas.\n\n"
        f"TEXTO:\n{raw}"
    )
    resp, used_model = _generate_with_retry(
        client,
        gem_model,
        contents=prompt,
        config=types.GenerateContentConfig(temperature=0.35),
    )
    translated = (resp.text or "").strip()
    out_text = apply_replacement_rules(translated, active_replacements, "books")
    return {"translated": out_text, "model_used": f"gemini/{used_model}"}


def translate_media_cues_active_engine(texts: list[str]) -> tuple[list[str], str]:
    """Translate a list of subtitle cue lines using the currently configured translation engine."""
    if not texts:
        return [], ""

    settings = get_settings()
    engine = (settings.get("translation_engine") or "gemini").strip().lower()
    model_id = (settings.get("local_model_id") or "nllb-600m").strip()
    source_lang = (settings.get("source_lang") or "eng_Latn").strip()
    target_lang = (settings.get("target_lang") or "spa_Latn_AR").strip()

    src_info = get_language_entry(source_lang, LANGUAGE_OPTIONS[0])
    tgt_info = get_language_entry(target_lang, LANGUAGE_OPTIONS[1])
    style_guide = get_style_guide_markdown() if target_lang == "spa_Latn_AR" else ""

    conn = get_conn()
    try:
        active_replacements = list_replacement_rules(conn=conn, only_enabled=True)
    finally:
        conn.close()

    non_empty_indices = [i for i, t in enumerate(texts) if (t or "").strip()]
    out_lines = list(texts)
    if not non_empty_indices:
        return out_lines, engine

    if engine == "nllb":
        if model_id not in ("nllb-600m", "nllb-1.3b"):
            model_id = "nllb-600m"
        translator, sp = _get_nllb_runner(model_id)
        tokenized = [
            [src_info["nllb_code"]] + sp.encode(texts[i].strip(), out_type=str) + ["</s>"]
            for i in non_empty_indices
        ]
        res_list = translator.translate_batch(
            tokenized,
            target_prefix=[[tgt_info["nllb_code"]]] * len(tokenized),
            beam_size=2,
            max_decoding_length=256,
        )
        for i, tr_res in zip(non_empty_indices, res_list):
            hyp = tr_res.hypotheses[0]
            if hyp and hyp[0] == tgt_info["nllb_code"]:
                hyp = hyp[1:]
            tr = sp.decode(hyp).strip()
            out_lines[i] = apply_replacement_rules(tr, active_replacements, "subtitles")
        return out_lines, f"nllb/{model_id}"

    if engine == "gguf":
        if model_id not in ("qwen2.5-3b", "gemma-3-4b"):
            model_id = "qwen2.5-3b"
        _ensure_llama_server_running(model_id)
        sys_msg = (
            f"You are an expert literary translator for Thief video/audio subtitles translating from "
            f"{src_info['prompt']} to {tgt_info['prompt']}.\n"
            f"{style_guide[:500]}\n"
            "STRICT OUTPUT FORMAT: Return ONLY a valid JSON array with one object per input item:\n"
            '[{"idx": 0, "text": "..."}]\n'
            "Preserve Thief lore proper nouns (Garrett, Hammerites, Keepers, Mechanists, Pagans)."
        )
        for start in range(0, len(non_empty_indices), 10):
            chunk_ids = non_empty_indices[start : start + 10]
            items = [{"idx": i, "text": texts[i].strip()} for i in chunk_ids]
            raw = _call_llama_chat(
                sys_msg,
                json.dumps(items, ensure_ascii=False, indent=2),
                max_tokens=1536,
                model_id=model_id,
            )
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.IGNORECASE | re.DOTALL)
            m_arr = re.search(r"\[.*\]", cleaned, re.DOTALL)
            if m_arr:
                cleaned = m_arr.group(0)
            parsed_map: dict[int, str] = {}
            try:
                parsed = json.loads(cleaned)
                if isinstance(parsed, list):
                    for obj in parsed:
                        if isinstance(obj, dict) and "idx" in obj:
                            parsed_map[int(obj["idx"])] = str(obj.get("text") or "").strip()
            except Exception:
                parsed_map = {}

            for i in chunk_ids:
                tr = parsed_map.get(i)
                if not tr:
                    tr = _call_llama_chat(
                        f"Translate this Thief subtitle line from {src_info['prompt']} to {tgt_info['prompt']}. Return ONLY the translated line.",
                        texts[i].strip(),
                        max_tokens=384,
                        model_id=model_id,
                    ).strip()
                out_lines[i] = apply_replacement_rules(tr, active_replacements, "subtitles")
        return out_lines, f"gguf/{model_id}"

    # Default: Gemini API
    from google.genai import types
    from .gemini_service import _generate_with_retry, _get_client_and_model

    client, gem_model = _get_client_and_model()
    used_model_name = gem_model
    for start in range(0, len(non_empty_indices), 25):
        chunk_ids = non_empty_indices[start : start + 25]
        items = [{"idx": i, "text": texts[i].strip()} for i in chunk_ids]
        prompt = (
            f"Sos un traductor experto en el universo Thief (Dark Project / Metal Age).\n"
            f"Traducí estas líneas de subtítulos de cinemáticas/diálogos de {src_info['prompt']} a {tgt_info['prompt']}.\n"
            f"{style_guide[:700]}\n"
            "Devolvé ÚNICAMENTE un JSON array válido con formato [{\"idx\": 0, \"text\": \"...\"}].\n\n"
            + json.dumps(items, ensure_ascii=False, indent=2)
        )
        resp, used_model_name = _generate_with_retry(
            client,
            gem_model,
            contents=prompt,
            config=types.GenerateContentConfig(temperature=0.3),
        )
        raw = (resp.text or "").strip()
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE | re.DOTALL)
        m_arr = re.search(r"\[.*\]", cleaned, re.DOTALL)
        if m_arr:
            cleaned = m_arr.group(0)
        parsed = json.loads(cleaned)
        parsed_map = {int(obj["idx"]): str(obj.get("text") or "").strip() for obj in parsed if isinstance(obj, dict) and "idx" in obj}
        for i in chunk_ids:
            tr = parsed_map.get(i, "").strip()
            if tr:
                out_lines[i] = apply_replacement_rules(tr, active_replacements, "subtitles")
    return out_lines, f"gemini/{used_model_name}"
