"""
SQLite Database & Persistence Layer for Thief Lore & Translation Studio.

Stores:
- App configuration (paths to MXPack-Thief, Gemini API key, preferred Gemini model)
- Canonical Lore Glossary (`glossary_terms`)
- Living Style Guide (`style_guides` + versioned history)
- Correction Memory (`correction_memory` — learns from human edits & resolved 'A VER' flags)
- Parallel Base Game Corpus (`corpus_entries` + FTS5 index across Thief 1 & Thief 2)
- Fan Mission Projects (`projects`), Text Segments (`segments`), and Audio/Movie Cues (`media_assets`)
"""

from __future__ import annotations

import json
import os
import pathlib
import sqlite3
import sys
from datetime import datetime, timezone
from typing import Any

from .lore_seed import DEFAULT_GLOSSARY, DEFAULT_STYLE_GUIDE_ES_AR, FACTION_REGISTERS

if getattr(sys, "frozen", False):
    # Running as a compiled PyInstaller binary:
    # - Bundled read-only assets live in `sys._MEIPASS`
    # - Persistent user `data/` lives right next to the executable (100% portable!)
    BUNDLE_DIR = pathlib.Path(getattr(sys, "_MEIPASS", pathlib.Path(sys.executable).parent))
    ROOT_DIR = pathlib.Path(sys.executable).resolve().parent
else:
    ROOT_DIR = pathlib.Path(__file__).resolve().parents[2]
    BUNDLE_DIR = ROOT_DIR

DATA_DIR = ROOT_DIR / "data"
DB_PATH = DATA_DIR / "thief_translator.sqlite3"
STYLE_GUIDE_MD_PATH = DATA_DIR / "guia_estilo_argentina.md"
MEDIA_CACHE_DIR = DATA_DIR / "media_cache"
EXPORTS_DIR = DATA_DIR / "exports"
MODELS_DIR = DATA_DIR / "models"

def _detect_default_mxpack_path() -> str:
    # Si TTT.exe corre desde <MXPack>\ArgenTafferTweaks\Traductor\TTT.exe
    if ROOT_DIR.parent.name.lower() == "argentaffertweaks":
        pack_root = ROOT_DIR.parents[1]
        if pack_root.exists():
            return str(pack_root)
    if pathlib.Path(r"C:\MXP.dev\MXPack-Thief").exists():
        return r"C:\MXP.dev\MXPack-Thief"
    return ""


DEFAULT_MXPACK_PATH = _detect_default_mxpack_path()


def resolve_angelloader_dir(settings: dict[str, str] | None = None) -> pathlib.Path | None:
    """Locate the AngelLoader folder from explicit setting or `<mxpack_path>/AngelLoader`."""
    cfg = settings if settings is not None else get_settings()
    custom = (cfg.get("angelloader_dir") or "").strip()
    if custom:
        p = pathlib.Path(custom)
        if p.exists():
            return p
    mxp = (cfg.get("mxpack_path") or "").strip()
    if mxp:
        cand = pathlib.Path(mxp) / "AngelLoader"
        if cand.exists():
            return cand
    if DEFAULT_MXPACK_PATH:
        cand = pathlib.Path(DEFAULT_MXPACK_PATH) / "AngelLoader"
        if cand.exists():
            return cand
    return None


def _read_cam_mod_fm_path(game_dir: pathlib.Path) -> pathlib.Path:
    """Read `fm_path` from `cam_mod.ini` if set, otherwise `<game_dir>/FMs`."""
    cam_mod = game_dir / "cam_mod.ini"
    if cam_mod.exists():
        try:
            for ln in cam_mod.read_text(encoding="cp1252", errors="replace").splitlines():
                s = ln.strip()
                if not s or s.startswith(";"):
                    continue
                if s.lower().startswith("fm_path") and len(s) > 7 and s[7].isspace():
                    val = s[7:].strip().strip('"').strip("'")
                    if val:
                        p = pathlib.Path(val)
                        return p if p.is_absolute() else (game_dir / p).resolve()
        except Exception:
            pass
    return game_dir / "FMs"


def read_angelloader_paths(settings: dict[str, str] | None = None) -> dict[str, Any]:
    """Parse `AngelLoader/Data/Config.ini` to get T1/T2 game directories and installed FMs folders."""
    al_dir = resolve_angelloader_dir(settings)
    info: dict[str, Any] = {
        "angelloader_dir": al_dir,
        "t1_dir": None,
        "t2_dir": None,
        "t1_fms_dir": None,
        "t2_fms_dir": None,
    }
    if not al_dir:
        return info
    cfg_ini = al_dir / "Data" / "Config.ini"
    if cfg_ini.exists():
        try:
            for ln in cfg_ini.read_text(encoding="utf-8", errors="replace").splitlines():
                s = ln.strip()
                if "=" not in s:
                    continue
                k, v = s.split("=", 1)
                k_low = k.strip().lower()
                val = v.strip()
                if not val:
                    continue
                if k_low == "t1exe":
                    p = pathlib.Path(val).parent
                    if p.exists():
                        info["t1_dir"] = p
                        info["t1_fms_dir"] = _read_cam_mod_fm_path(p)
                elif k_low == "t2exe":
                    p = pathlib.Path(val).parent
                    if p.exists():
                        info["t2_dir"] = p
                        info["t2_fms_dir"] = _read_cam_mod_fm_path(p)
        except Exception:
            pass
    return info


def read_angelloader_installed_fms(settings: dict[str, str] | None = None) -> dict[tuple[str, str], dict[str, str]]:
    """
    Parse `AngelLoader/Data/FMData.ini` and return metadata for installed FMs:
    `{(game_code, installed_dir_lower): {"title": ..., "author": ..., "archive": ...}}`.
    """
    al_dir = resolve_angelloader_dir(settings)
    if not al_dir:
        return {}
    fmdata = al_dir / "Data" / "FMData.ini"
    if not fmdata.exists():
        return {}

    out: dict[tuple[str, str], dict[str, str]] = {}
    cur: dict[str, str] = {}

    def _flush() -> None:
        if not cur:
            return
        if cur.get("Installed", "").lower() != "true":
            return
        idir = cur.get("InstalledDir", "").strip()
        g_raw = cur.get("Game", "").strip().lower()
        if not idir or g_raw not in ("thief1", "thief2"):
            return
        gcode = "T1" if g_raw == "thief1" else "T2"
        out[(gcode, idir.lower())] = {
            "title": cur.get("Title", "").strip() or idir,
            "author": cur.get("Author", "").strip(),
            "archive": cur.get("Archive", "").strip(),
        }

    try:
        for ln in fmdata.read_text(encoding="utf-8", errors="replace").splitlines():
            s = ln.strip()
            if s == "[FM]":
                _flush()
                cur = {}
            elif "=" in s:
                k, v = s.split("=", 1)
                cur[k.strip()] = v.strip()
        _flush()
    except Exception:
        pass
    return out


def resolve_game_dir(game: str, settings: dict[str, str] | None = None) -> pathlib.Path | None:
    """Resolve Thief 1 or Thief 2 installation directory (explicit setting -> AngelLoader Config.ini -> pack root)."""
    cfg = settings if settings is not None else get_settings()
    g = game.upper()
    if g == "T1":
        custom = (cfg.get("thief1_dir") or "").strip()
        if custom:
            return pathlib.Path(custom)
        al = read_angelloader_paths(cfg)
        if al["t1_dir"]:
            return al["t1_dir"]
        mxp = (cfg.get("mxpack_path") or "").strip()
        return (pathlib.Path(mxp) / "Thief - The Dark Project") if mxp else None
    custom = (cfg.get("thief2_dir") or "").strip()
    if custom:
        return pathlib.Path(custom)
    al = read_angelloader_paths(cfg)
    if al["t2_dir"]:
        return al["t2_dir"]
    mxp = (cfg.get("mxpack_path") or "").strip()
    return (pathlib.Path(mxp) / "Thief 2 - The Metal Age") if mxp else None


def resolve_fm_search_dirs(
    game: str, settings: dict[str, str] | None = None
) -> list[tuple[str, pathlib.Path]]:
    """Return deduplicated `(label, path)` folders containing installed/unpacked Fan Missions (`FMs/`)."""
    cfg = settings if settings is not None else get_settings()
    g = game.upper()
    key = "t1_fms_dir" if g == "T1" else "t2_fms_dir"
    raw_custom = (cfg.get(key) or "").strip()

    candidates: list[tuple[str, pathlib.Path]] = []
    seen: set[str] = set()

    def _add(label: str, p: pathlib.Path | None) -> None:
        if not p or not p.exists() or not p.is_dir():
            return
        norm = p.resolve().as_posix().lower()
        if norm not in seen:
            seen.add(norm)
            candidates.append((label, p))

    al = read_angelloader_paths(cfg)
    _add("AngelLoader (Instaladas)", al["t1_fms_dir"] if g == "T1" else al["t2_fms_dir"])

    if raw_custom:
        for chunk in raw_custom.replace("\r", "\n").replace(";", "\n").split("\n"):
            part = chunk.strip().strip('"').strip("'")
            if part:
                p = pathlib.Path(part)
                _add(p.name or "FMs (Personalizada)", p)

    gdir = resolve_game_dir(g, cfg)
    if gdir and gdir.exists():
        _add("FMs (Instaladas)", _read_cam_mod_fm_path(gdir))

    return candidates


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_conn() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    MEDIA_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_db() -> None:
    conn = get_conn()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS glossary_terms (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                term_en TEXT NOT NULL UNIQUE COLLATE NOCASE,
                term_es TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'lore',
                status TEXT NOT NULL DEFAULT 'locked', -- locked | review_default | learned
                alternatives_json TEXT NOT NULL DEFAULT '[]',
                notes TEXT NOT NULL DEFAULT '',
                usage_count INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS replacement_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                find_text TEXT NOT NULL UNIQUE COLLATE NOCASE,
                replace_text TEXT NOT NULL,
                match_whole_word INTEGER NOT NULL DEFAULT 1,
                case_sensitive INTEGER NOT NULL DEFAULT 0,
                preserve_case INTEGER NOT NULL DEFAULT 1,
                is_regex INTEGER NOT NULL DEFAULT 0,
                scope_category TEXT NOT NULL DEFAULT '',
                enabled INTEGER NOT NULL DEFAULT 1,
                notes TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS correction_memory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER,
                category TEXT NOT NULL DEFAULT 'books',
                register TEXT NOT NULL DEFAULT 'garrett',
                source_en TEXT NOT NULL,
                ai_draft_es TEXT NOT NULL,
                human_final_es TEXT NOT NULL,
                resolved_terms_json TEXT NOT NULL DEFAULT '[]',
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS corpus_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                game TEXT NOT NULL,           -- T1 | T2
                category TEXT NOT NULL,       -- strings | books | goals | subtitles
                file_key TEXT NOT NULL,       -- e.g. objnames.str, m02b01.str, miss1/goals.str
                entry_key TEXT NOT NULL,      -- e.g. name_blackjack, page_0, gar0101
                text_en TEXT NOT NULL DEFAULT '',
                text_es TEXT NOT NULL DEFAULT ''
            );

            CREATE INDEX IF NOT EXISTS idx_corpus_lookup
                ON corpus_entries(category, file_key, entry_key);

            CREATE VIRTUAL TABLE IF NOT EXISTS corpus_fts USING fts5(
                game,
                category,
                file_key,
                entry_key,
                text_en,
                text_es,
                content='corpus_entries',
                content_rowid='id'
            );

            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                game TEXT NOT NULL,           -- T1 | T2
                project_kind TEXT NOT NULL DEFAULT 'fm', -- fm | base_game
                fm_path TEXT NOT NULL,
                archive_path TEXT NOT NULL DEFAULT '',
                active_miss_num INTEGER NOT NULL DEFAULT 0,
                readme_excerpt TEXT NOT NULL DEFAULT '',
                mission_synopsis_es TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS segments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                category TEXT NOT NULL,       -- goals | titles | books | objects | subtitles | scripts
                file_rel_path TEXT NOT NULL,  -- relative to FM root, e.g. books/thief.str
                entry_index INTEGER NOT NULL DEFAULT 0,
                entry_key TEXT NOT NULL,      -- Page_0, text_0, Name_cavmask, gold1#0
                source_en TEXT NOT NULL,
                reference_es TEXT NOT NULL DEFAULT '',
                ai_draft_es TEXT NOT NULL DEFAULT '',
                target_es TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending',
                -- statuses: pending | base_match | ai_draft | needs_review | approved
                needs_review INTEGER NOT NULL DEFAULT 0, -- 1 = marcado "A VER"
                review_flags_json TEXT NOT NULL DEFAULT '[]',
                -- [{term_en, term_es, alternatives:[], reason, resolved:bool}]
                translator_note TEXT NOT NULL DEFAULT '',
                register_hint TEXT NOT NULL DEFAULT 'garrett',
                template_group TEXT NOT NULL DEFAULT '',
                template_numbers_json TEXT NOT NULL DEFAULT '[]',
                is_active_mission INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL,
                UNIQUE(project_id, file_rel_path, entry_index, entry_key)
            );

            CREATE INDEX IF NOT EXISTS idx_segments_project_status
                ON segments(project_id, status, needs_review);
            CREATE INDEX IF NOT EXISTS idx_segments_project_cat
                ON segments(project_id, category);
            CREATE INDEX IF NOT EXISTS idx_segments_template
                ON segments(project_id, template_group);

            CREATE TABLE IF NOT EXISTS segment_variants (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                segment_id INTEGER NOT NULL REFERENCES segments(id) ON DELETE CASCADE,
                model_label TEXT NOT NULL,
                target_es TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_segment_variants_seg
                ON segment_variants(segment_id);

            CREATE TABLE IF NOT EXISTS media_assets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                asset_kind TEXT NOT NULL,     -- movie | player_voice | custom_convo | bark_bank
                rel_path TEXT NOT NULL,       -- Movies/b17.avi, snd/Garrett/gold1.wav
                sound_id TEXT NOT NULL,       -- movie/b17, gold1
                speaker_hint TEXT NOT NULL DEFAULT '',
                duration_ms INTEGER NOT NULL DEFAULT 0,
                transcribed INTEGER NOT NULL DEFAULT 0,
                cues_json TEXT NOT NULL DEFAULT '[]',
                -- [{time_ms, length_ms, text_en, text_es, needs_review, note}]
                status TEXT NOT NULL DEFAULT 'pending',
                updated_at TEXT NOT NULL,
                UNIQUE(project_id, rel_path)
            );
            """
        )

        # Seed default settings if absent
        now = utc_now_iso()
        defaults = {
            "mxpack_path": DEFAULT_MXPACK_PATH,
            "angelloader_dir": "",
            "thief1_dir": "",
            "thief2_dir": "",
            "t1_fms_dir": "",
            "t2_fms_dir": "",
            "gemini_api_key": os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "",
            "gemini_model": "gemini-2.5-flash",
            "translation_engine": "gemini",
            "local_model_id": "nllb-600m",
            "source_lang": "eng_Latn",
            "target_lang": "spa_Latn_AR",
            "overlay_active_paths": "true",
            "export_subfolder_name": "_TraduExport",
            "export_custom_path": "",
        }
        for k, v in defaults.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings(key, value, updated_at) VALUES (?, ?, ?)",
                (k, v, now),
            )

        # Seed glossary if empty
        cnt = conn.execute("SELECT COUNT(*) FROM glossary_terms").fetchone()[0]
        if cnt == 0:
            for item in DEFAULT_GLOSSARY:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO glossary_terms
                        (term_en, term_es, category, status, alternatives_json, notes, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["term_en"],
                        item["term_es"],
                        item["category"],
                        item["status"],
                        json.dumps(item.get("alternatives", []), ensure_ascii=False),
                        item.get("notes", ""),
                        now,
                    ),
                )

        # Safe schema migrations for existing DBs
        existing_rcols = {
            r["name"] for r in conn.execute("PRAGMA table_info(replacement_rules)").fetchall()
        }
        if "is_regex" not in existing_rcols:
            conn.execute("ALTER TABLE replacement_rules ADD COLUMN is_regex INTEGER NOT NULL DEFAULT 0;")
        if "scope_category" not in existing_rcols:
            conn.execute("ALTER TABLE replacement_rules ADD COLUMN scope_category TEXT NOT NULL DEFAULT '';")

        existing_pcols = {
            r["name"] for r in conn.execute("PRAGMA table_info(projects)").fetchall()
        }
        if "project_kind" not in existing_pcols:
            conn.execute("ALTER TABLE projects ADD COLUMN project_kind TEXT NOT NULL DEFAULT 'fm';")

        existing_scols = {
            r["name"] for r in conn.execute("PRAGMA table_info(segments)").fetchall()
        }
        if "reference_es" not in existing_scols:
            conn.execute("ALTER TABLE segments ADD COLUMN reference_es TEXT NOT NULL DEFAULT '';")

        # Remove deprecated special loot regex rule if it was seeded previously
        conn.execute(
            "DELETE FROM replacement_rules WHERE is_regex = 1 AND (find_text LIKE '%bot[ií]n%' OR find_text LIKE '%botin%')"
        )

        # Seed replacement rules if missing
        from .replacements import DEFAULT_REPLACEMENT_RULES
        for rr in DEFAULT_REPLACEMENT_RULES:
            conn.execute(
                """
                INSERT OR IGNORE INTO replacement_rules
                    (find_text, replace_text, match_whole_word, case_sensitive, preserve_case, is_regex, scope_category, enabled, notes, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rr["find_text"],
                    rr["replace_text"],
                    rr.get("match_whole_word", 1),
                    rr.get("case_sensitive", 0),
                    rr.get("preserve_case", 1),
                    rr.get("is_regex", 0),
                    rr.get("scope_category", ""),
                    rr.get("enabled", 1),
                    rr.get("notes", ""),
                    now,
                ),
            )

        # Seed living Markdown style guide on disk if not present
        if not STYLE_GUIDE_MD_PATH.exists():
            STYLE_GUIDE_MD_PATH.write_text(DEFAULT_STYLE_GUIDE_ES_AR, encoding="utf-8")

        conn.commit()
    finally:
        conn.close()


def get_settings(conn: sqlite3.Connection | None = None) -> dict[str, str]:
    own = conn is None
    c = conn or get_conn()
    try:
        rows = c.execute("SELECT key, value FROM settings").fetchall()
        out = {r["key"]: r["value"] for r in rows}
        # Fallback to env var if DB key is blank
        if not out.get("gemini_api_key"):
            env_k = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
            if env_k:
                out["gemini_api_key"] = env_k
        return out
    finally:
        if own:
            c.close()


def update_settings(updates: dict[str, Any]) -> dict[str, str]:
    conn = get_conn()
    try:
        now = utc_now_iso()
        for k, v in updates.items():
            conn.execute(
                """
                INSERT INTO settings(key, value, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (k, str(v), now),
            )
        conn.commit()
        return get_settings(conn)
    finally:
        conn.close()


def get_style_guide_markdown() -> str:
    if STYLE_GUIDE_MD_PATH.exists():
        return STYLE_GUIDE_MD_PATH.read_text(encoding="utf-8")
    return DEFAULT_STYLE_GUIDE_ES_AR


def save_style_guide_markdown(content: str) -> str:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    STYLE_GUIDE_MD_PATH.write_text(content, encoding="utf-8")
    return content


def get_faction_registers() -> dict[str, dict[str, str]]:
    return FACTION_REGISTERS


def save_segment_variant(
    conn: sqlite3.Connection,
    segment_id: int,
    model_label: str,
    target_es: str,
    preserve_previous: str = "",
) -> None:
    """Persist a model/manual translation version so users can compare/restore without re-translating."""
    clean_es = (target_es or "").strip()
    if not clean_es:
        return
    now = utc_now_iso()
    prev_clean = (preserve_previous or "").strip()
    if prev_clean and prev_clean != clean_es:
        cnt = conn.execute(
            "SELECT COUNT(*) FROM segment_variants WHERE segment_id = ?",
            (segment_id,),
        ).fetchone()[0]
        if cnt == 0:
            conn.execute(
                "INSERT INTO segment_variants(segment_id, model_label, target_es, created_at) VALUES (?, ?, ?, ?)",
                (segment_id, "Anterior", prev_clean, now),
            )

    existing = conn.execute(
        "SELECT id FROM segment_variants WHERE segment_id = ? AND model_label = ?",
        (segment_id, model_label),
    ).fetchone()
    if existing:
        conn.execute(
            "UPDATE segment_variants SET target_es = ?, created_at = ? WHERE id = ?",
            (clean_es, now, existing["id"]),
        )
    else:
        conn.execute(
            "INSERT INTO segment_variants(segment_id, model_label, target_es, created_at) VALUES (?, ?, ?, ?)",
            (segment_id, model_label, clean_es, now),
        )
