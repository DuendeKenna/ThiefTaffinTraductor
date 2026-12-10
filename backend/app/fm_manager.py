"""
Fan Mission Discovery, Ingestion, Validation, Backup/Rollback, and Dark Engine Exporter.

Handles:
- Scanning `Thief - The Dark Project` & `Thief 2 - The Metal Age` (`FMs Collection` + `FMs`),
  supporting both unpacked folders and `.zip` / `.7z` archives (via `AngelLoader\\7z64\\7z.exe`).
- Extracting all translatable text assets (`books`, `strings`, `intrface/.../goals.str`,
  `subtitles`, `sq_scripts`) while honoring `_backup_original_en` so re-imports stay pure English.
- Automatic Base-Game Corpus pre-matching (`OBJNAMES`, `OBJDESCS`, `Titles`), active mission
  detection from `missflag.str`, Faction Register auto-inference, and Template Group linking
  (e.g. `15274.str` .. `83625.str`).
- Discovering custom audio dialogues (`snd/**`) & briefing movies (`Movies/**`) and extracting
  playable `.mp4`/`.mp3` previews via `AngelLoader\\ffmpeg\\ffmpeg.exe`.
- Exporting safe `Thief-MXP-ES` binary `.STR` & `SUB1` `.SUB` files with 1-click Rollback and
  standalone `[ES-AR].zip` package generation for AngelLoader.
"""

from __future__ import annotations

import json
import pathlib
import re
import shutil
import subprocess
import zipfile
from typing import Any

from .codec import TargetKind, decode_thief_bytes, validate_segment_gameplay
from .corpus import _norm_ws, _read_crf_str_map, build_exact_base_lookup, ensure_corpus_indexed
from .logger import log_error
from .db import (
    DATA_DIR,
    EXPORTS_DIR,
    MEDIA_CACHE_DIR,
    get_conn,
    get_settings,
    read_angelloader_installed_fms,
    resolve_angelloader_dir,
    resolve_fm_search_dirs,
    resolve_game_dir,
    utc_now_iso,
)
from .parsers import (
    apply_template_numbers,
    compute_template_signature,
    generate_newdark_sub_bytes,
    parse_str_bytes,
    parse_sub_bytes,
    rebuild_str_bytes,
    rebuild_sub_bytes,
    scan_squirrel_hud_strings,
)

BACKUP_DIR_NAME = "_backup_original_en"
BASE_GAME_BACKUP_DIR_NAME = "_backup_original_es"
UNPACKED_FMS_DIR = DATA_DIR / "unpacked_fms"

SFX_SKIP_DIRS = {
    "feet",
    "sfx",
    "amb",
    "amb_stereo",
    "ambient",
    "music",
    "weapons",
    "mechanics",
    "vehicle",
    "smoke",
    "water",
    "doors",
}


def _slugify(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", name.strip().lower()).strip("-")
    return s[:80] or "fm"


def get_tool_paths(
    mxpack_path: str, need_video: bool = False
) -> tuple[pathlib.Path | None, pathlib.Path | None]:
    """
    Locate 7z and ffmpeg:
    - For 7z: prefer AngelLoader's 7z.exe on Windows, fallback to system PATH.
    - For ffmpeg: AngelLoader's bundled ffmpeg.exe is audio-only, so when `need_video=True`
      (or anytime available), prefer system PATH or `imageio-ffmpeg` (which supports Indeo/AVI -> MP4).
    """
    mxp = pathlib.Path(mxpack_path) if mxpack_path else pathlib.Path("")
    seven_z = (mxp / "AngelLoader" / "7z64" / "7z.exe") if mxpack_path else None
    if not seven_z or not seven_z.exists():
        sys_7z = shutil.which("7z") or shutil.which("7zz") or shutil.which("7za")
        seven_z = pathlib.Path(sys_7z) if sys_7z else None

    ffmpeg: pathlib.Path | None = None
    sys_ff = shutil.which("ffmpeg")
    if sys_ff:
        ffmpeg = pathlib.Path(sys_ff)
    if not ffmpeg or not ffmpeg.exists():
        try:
            import imageio_ffmpeg  # type: ignore

            iff = pathlib.Path(imageio_ffmpeg.get_ffmpeg_exe())
            if iff.exists():
                ffmpeg = iff
        except Exception:
            pass
    if (not ffmpeg or not ffmpeg.exists()) and not need_video and mxpack_path:
        al_ff = mxp / "AngelLoader" / "ffmpeg" / "ffmpeg.exe"
        if al_ff.exists():
            ffmpeg = al_ff

    return (
        seven_z if (seven_z and seven_z.exists()) else None,
        ffmpeg if (ffmpeg and ffmpeg.exists()) else None,
    )


def discover_base_games() -> list[dict[str, Any]]:
    """Return the configured Thief 1 and Thief 2 base game installations ready to import."""
    settings = get_settings()
    conn = get_conn()
    try:
        imported_by_slug = {
            r["slug"]: dict(r)
            for r in conn.execute("SELECT * FROM projects WHERE project_kind = 'base_game'").fetchall()
        }
    finally:
        conn.close()

    defs = [
        ("T1", "base-game-t1", "Thief: The Dark Project / Gold (Juego Original)", resolve_game_dir("T1", settings)),
        ("T2", "base-game-t2", "Thief II: The Metal Age (Juego Original)", resolve_game_dir("T2", settings)),
    ]
    out: list[dict[str, Any]] = []
    for code, slug, label, gdir in defs:
        if gdir and gdir.exists():
            proj = imported_by_slug.get(slug)
            out.append(
                {
                    "game": code,
                    "slug": slug,
                    "title": label,
                    "path": str(gdir),
                    "imported_project_id": proj["id"] if proj else None,
                    "has_backup": (gdir / BASE_GAME_BACKUP_DIR_NAME).exists(),
                }
            )
    return out


def _read_fm_existing_spanish_ref(fm_dir: pathlib.Path, rel_path: str, is_sub: bool = False) -> dict[str, str]:
    """
    If a Fan Mission already ships a `spanish/` translation for `rel_path`, parse it as
    `{entry_key_lower: spanish_text}` so the editor shows it as Reference ES!
    """
    sp_rel = _localized_spanish_rel_path(rel_path)
    if sp_rel.lower() == rel_path.lower():
        return {}
    sp_path = fm_dir / sp_rel
    if not sp_path.exists():
        return {}
    # Avoid treating our own previously exported files as third-party reference if `_backup_original_en` exists
    # unless a Spanish backup exists. Still safe & helpful if the FM shipped `spanish/` originally!
    try:
        raw = sp_path.read_bytes()
        if is_sub:
            ps = parse_sub_bytes(raw, source_hint="spanish")
            return {f"{ln.sound_id.lower()}#{ln.sub_index}": ln.text for ln in ps.lines}
        parsed = parse_str_bytes(raw, filename=sp_path.name, source_hint="spanish")
        return {e.key.lower(): e.value for e in parsed.entries if e.translatable}
    except Exception:
        return {}


def discover_available_fms() -> list[dict[str, Any]]:
    """List unpacked/installed Fan Missions from AngelLoader and configured T1/T2 FM folders."""
    settings = get_settings()
    al_dir = resolve_angelloader_dir(settings)
    installed_meta = read_angelloader_installed_fms(settings)
    angelloader_strict = bool(al_dir and (al_dir / "Data" / "FMData.ini").exists())
    games = [
        ("T1", "Thief: The Dark Project / Gold"),
        ("T2", "Thief II: The Metal Age"),
    ]
    conn = get_conn()
    try:
        imported_by_path = {
            pathlib.Path(r["fm_path"]).resolve().as_posix().lower(): dict(r)
            for r in conn.execute("SELECT * FROM projects").fetchall()
            if r["fm_path"]
        }
    finally:
        conn.close()

    results: list[dict[str, Any]] = []
    seen_dirs: set[str] = set()

    export_sub_low = (settings.get("export_subfolder_name") or "_TraduExport").strip().lower()
    skip_export_dirs = {"_tradus", "_traduexport", export_sub_low}
    for game_code, game_label in games:
        for folder_label, base in resolve_fm_search_dirs(game_code, settings):
            if not base.exists():
                continue
            for item in sorted(base.iterdir(), key=lambda x: x.name.lower()):
                if not item.is_dir():
                    continue
                if item.name.startswith(".") or item.name.lower() in skip_export_dirs:
                    continue
                norm = item.resolve().as_posix().lower()
                if norm in seen_dirs:
                    continue
                seen_dirs.add(norm)
                meta = installed_meta.get((game_code, item.name.lower()))
                if angelloader_strict and meta is None:
                    continue
                meta = meta or {}
                proj = imported_by_path.get(norm)
                has_backup = (item / BACKUP_DIR_NAME).exists()
                results.append(
                    {
                        "game": game_code,
                        "game_label": game_label,
                        "source_bucket": folder_label,
                        "name": meta.get("title") or item.name,
                        "author": meta.get("author", ""),
                        "installed_dir": item.name,
                        "kind": "directory",
                        "path": str(item),
                        "archive_path": "",
                        "imported_project_id": proj["id"] if proj else None,
                        "has_backup": has_backup,
                    }
                )
    return results


def infer_register_hint(category: str, rel_path: str, text_en: str) -> str:
    """Heuristically infer the best Thief lore/faction voice register for a segment."""
    if category == "goals":
        return "garrett"
    if category in ("objects", "titles", "scripts"):
        return "ui_system"

    low = text_en.lower()
    fname = pathlib.Path(rel_path).stem.lower()

    # Check archaic liturgical English (thou, thy, thee, hath, shall, -eth)
    if re.search(r"\b(thy|thee|thou|thine|hath|doth|shalt)\b", low) or fname in (
        "hammerites",
        "punish",
    ):
        return "hammerite_liturgical"

    if any(
        w in low
        for w in (
            "father karras",
            "hail karras",
            "elder brother",
            "sister ",
            "brother ",
            "novice",
            "coolant",
            "worker bot",
            "growth chamber",
            "saint cavador",
        )
    ) or fname in ("newbies", "procedures", "dontgetit", "engineerfinal", "finalstage", "refusal", "toxic"):
        return "mechanist_formal"

    if any(w in low for w in ("woodsie", "trickster", "pagan", "ham-heads", "sarnoth")) or fname in (
        "sorceress",
    ):
        return "pagan"

    if any(
        w in low
        for w in ("archmage", "aetherial realm", "alchemical", "necromancer", "lady ", "sir ", "honourable")
    ) or fname in ("resurrect", "elems", "bharab", "harvald", "vanvernon"):
        return "noble_mage"

    if len(text_en.strip()) < 55 and "\n" not in text_en.strip():
        return "ui_system"

    return "thief_street"


def _detect_active_mission_number(fm_dir: pathlib.Path) -> int:
    """Parse `strings/missflag.str` to see which `miss_N` does NOT contain `skip`."""
    candidates = list((fm_dir / "strings").rglob("missflag.str")) if (fm_dir / "strings").exists() else []
    for mf in candidates:
        parsed = parse_str_bytes(mf.read_bytes(), filename=mf.name)
        for e in parsed.entries:
            m = re.match(r"^miss_(\d+)$", e.key.strip(), re.IGNORECASE)
            if m and "skip" not in e.value.lower():
                return int(m.group(1))
    # Fallback: check missN.mis in FM root
    for mis in fm_dir.glob("miss*.mis"):
        m = re.match(r"^miss(\d+)\.mis$", mis.name, re.IGNORECASE)
        if m:
            return int(m.group(1))
    return 0


def _read_original_bytes(fm_dir: pathlib.Path, rel_path: str) -> bytes:
    """If `_backup_original_en/<rel_path>` exists (from a prior in-place export), read the pure English backup!"""
    backup_candidate = fm_dir / BACKUP_DIR_NAME / rel_path
    if backup_candidate.exists():
        return backup_candidate.read_bytes()
    return (fm_dir / rel_path).read_bytes()


def _extract_archive_if_needed(archive_path: pathlib.Path, game: str, mxpack_path: str) -> pathlib.Path:
    UNPACKED_FMS_DIR.mkdir(parents=True, exist_ok=True)
    target_dir = UNPACKED_FMS_DIR / f"{game}_{_slugify(archive_path.stem)}"
    if target_dir.exists() and any(target_dir.iterdir()):
        return target_dir
    target_dir.mkdir(parents=True, exist_ok=True)

    if archive_path.suffix.lower() in (".zip", ".crf"):
        with zipfile.ZipFile(archive_path, "r") as zf:
            zf.extractall(target_dir)
        return target_dir

    seven_z, _ = get_tool_paths(mxpack_path)
    if not seven_z:
        raise RuntimeError(f"No se encontró 7z.exe en AngelLoader para descomprimir {archive_path.name}")
    subprocess.run(
        [str(seven_z), "x", str(archive_path), f"-o{target_dir}", "-y"],
        check=True,
        capture_output=True,
    )
    return target_dir


def import_or_refresh_fm(
    fm_path_str: str = "",
    archive_path_str: str = "",
    game: str = "T2",
) -> dict[str, Any]:
    """
    Ingest a Fan Mission into SQLite, preserving any human edits if re-scanning,
    pre-matching base-game entries from MXPack-Thief, linking randomized template groups,
    and registering custom audio/video dialogue assets.
    """
    ensure_corpus_indexed(force=False)
    settings = get_settings()
    mxpack_path = settings.get("mxpack_path", r"C:\MXP.dev\MXPack-Thief")

    archive_path = pathlib.Path(archive_path_str) if archive_path_str else None
    if fm_path_str:
        fm_dir = pathlib.Path(fm_path_str)
    elif archive_path and archive_path.exists():
        fm_dir = _extract_archive_if_needed(archive_path, game, mxpack_path)
    else:
        raise ValueError("Debés indicar una carpeta o archivo comprimido de Fan Mission válido.")

    if not fm_dir.exists():
        raise FileNotFoundError(f"No existe la ruta de misión: {fm_dir}")

    title = fm_dir.name
    slug = _slugify(f"{game}-{fm_dir.name}")
    active_miss = _detect_active_mission_number(fm_dir)

    # Read ReadME excerpt if available for narrative context!
    readme_excerpt = ""
    for rm in fm_dir.iterdir():
        if rm.is_file() and rm.stem.lower().startswith("readme") and rm.suffix.lower() in (".txt", ".doc", ".wri"):
            readme_excerpt = rm.read_text(encoding="cp1252", errors="replace")[:3500]
            break

    conn = get_conn()
    try:
        now = utc_now_iso()
        conn.execute(
            """
            INSERT INTO projects(slug, title, game, fm_path, archive_path, active_miss_num, readme_excerpt, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(slug) DO UPDATE SET
                fm_path=excluded.fm_path,
                archive_path=CASE WHEN excluded.archive_path != '' THEN excluded.archive_path ELSE projects.archive_path END,
                active_miss_num=excluded.active_miss_num,
                readme_excerpt=excluded.readme_excerpt,
                updated_at=excluded.updated_at
            """,
            (
                slug,
                title,
                game,
                str(fm_dir),
                str(archive_path) if archive_path else "",
                active_miss,
                readme_excerpt,
                now,
                now,
            ),
        )
        project_id = conn.execute("SELECT id FROM projects WHERE slug = ?", (slug,)).fetchone()["id"]
        base_lookup = build_exact_base_lookup(conn)

        # Collect all translatable `.str` files across `intrface`, `strings`, `books`
        # Skip `spanish` folders and `_backup_original_en` so we only ingest original English source!
        str_targets: list[tuple[str, pathlib.Path]] = []
        if (fm_dir / "intrface").exists():
            for p in sorted((fm_dir / "intrface").rglob("*.str")):
                rel = p.relative_to(fm_dir).as_posix()
                if "/spanish/" in f"/{rel.lower()}/":
                    continue
                cat = "goals" if p.name.lower() == "goals.str" else "objects"
                str_targets.append((cat, p))

        if (fm_dir / "strings").exists():
            for p in sorted((fm_dir / "strings").rglob("*.str")):
                rel = p.relative_to(fm_dir).as_posix()
                if "/spanish/" in f"/{rel.lower()}/":
                    continue
                cat = "titles" if p.name.lower() == "titles.str" else "objects"
                str_targets.append((cat, p))

        if (fm_dir / "books").exists():
            for p in sorted((fm_dir / "books").rglob("*.str")):
                rel = p.relative_to(fm_dir).as_posix()
                if "/spanish/" in f"/{rel.lower()}/":
                    continue
                str_targets.append(("books", p))

        # First pass: collect candidate segments so we can verify template groups with >= 2 members
        pending_segments: list[dict[str, Any]] = []
        sig_counts: dict[str, int] = {}

        for cat, full_p in str_targets:
            rel_path = full_p.relative_to(fm_dir).as_posix()
            raw = _read_original_bytes(fm_dir, rel_path)
            parsed = parse_str_bytes(raw, filename=full_p.name, source_hint="english")
            fstem_low = full_p.name.lower()
            fm_es_ref_map = _read_fm_existing_spanish_ref(fm_dir, rel_path, is_sub=False)

            for idx, entry in enumerate(parsed.entries):
                if not entry.translatable:
                    continue

                is_active = 1
                if cat == "titles" and active_miss > 0:
                    m_num = re.search(r"_(\d+)$", entry.key)
                    if m_num and int(m_num.group(1)) != active_miss:
                        is_active = 0

                # Check Base-Game exact match for strings (`OBJNAMES.STR`, `OBJDESCS.STR`, `TITLES.STR`)
                pre_target = ""
                pre_status = "pending"
                ref_es = fm_es_ref_map.get(entry.key.lower(), "")
                if cat in ("objects", "titles"):
                    hit = base_lookup.get((fstem_low, entry.key.lower()))
                    if hit:
                        norm_en_base, es_base = hit
                        if norm_en_base == _norm_ws(entry.value) or (cat == "titles" and not is_active):
                            # Light Rioplatense touch on 'Coste:' -> 'Costo:'
                            pre_target = re.sub(r"\bCoste\b", "Costo", es_base)
                            pre_status = "base_match"
                            if not ref_es:
                                ref_es = es_base

                sig, nums = (None, [])
                if cat == "books":
                    sig, nums = compute_template_signature(entry.value)
                    if sig:
                        sig_counts[sig] = sig_counts.get(sig, 0) + 1

                reg = infer_register_hint(cat, rel_path, entry.value)
                pending_segments.append(
                    {
                        "category": cat,
                        "file_rel_path": rel_path,
                        "entry_index": idx,
                        "entry_key": entry.key,
                        "source_en": entry.value,
                        "reference_es": ref_es,
                        "target_es": pre_target,
                        "status": pre_status,
                        "register_hint": reg,
                        "raw_sig": sig,
                        "nums": nums,
                        "is_active_mission": is_active,
                    }
                )

        # Also check existing `.sub` files if the FM ships English subtitles!
        if (fm_dir / "subtitles").exists():
            for p in sorted((fm_dir / "subtitles").rglob("*.sub")):
                rel_path = p.relative_to(fm_dir).as_posix()
                if "/spanish/" in f"/{rel_path.lower()}/" or p.name.lower() == "fm_generated_es.sub":
                    continue
                raw = _read_original_bytes(fm_dir, rel_path)
                ps = parse_sub_bytes(raw, source_hint="english")
                fm_sub_ref = _read_fm_existing_spanish_ref(fm_dir, rel_path, is_sub=True)
                for idx, ln in enumerate(ps.lines):
                    skey = f"{ln.sound_id}#{ln.sub_index}"
                    pending_segments.append(
                        {
                            "category": "subtitles",
                            "file_rel_path": rel_path,
                            "entry_index": idx,
                            "entry_key": skey,
                            "source_en": ln.text,
                            "reference_es": fm_sub_ref.get(skey.lower(), ""),
                            "target_es": "",
                            "status": "pending",
                            "register_hint": "garrett" if ln.sub_type == "player" else "thief_street",
                            "raw_sig": None,
                            "nums": [],
                            "is_active_mission": 1,
                        }
                    )

        # Check Squirrel HUD strings
        if (fm_dir / "sq_scripts").exists():
            for p in sorted((fm_dir / "sq_scripts").rglob("*.nut")):
                rel_path = p.relative_to(fm_dir).as_posix()
                hud_msgs = scan_squirrel_hud_strings(_read_original_bytes(fm_dir, rel_path))
                for idx, (line_no, msg) in enumerate(hud_msgs):
                    pending_segments.append(
                        {
                            "category": "scripts",
                            "file_rel_path": rel_path,
                            "entry_index": idx,
                            "entry_key": f"L{line_no}",
                            "source_en": msg,
                            "reference_es": "",
                            "target_es": "",
                            "status": "pending",
                            "register_hint": "ui_system",
                            "raw_sig": None,
                            "nums": [],
                            "is_active_mission": 1,
                        }
                    )

        # Upsert segments without clobbering existing human edits/AI drafts!
        for seg in pending_segments:
            t_group = seg["raw_sig"] if (seg["raw_sig"] and sig_counts.get(seg["raw_sig"], 0) >= 2) else ""
            t_nums = json.dumps(seg["nums"]) if t_group else "[]"
            conn.execute(
                """
                INSERT INTO segments(
                    project_id, category, file_rel_path, entry_index, entry_key,
                    source_en, reference_es, target_es, status, register_hint,
                    template_group, template_numbers_json, is_active_mission, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_id, file_rel_path, entry_index, entry_key) DO UPDATE SET
                    source_en=excluded.source_en,
                    reference_es=CASE WHEN excluded.reference_es != '' THEN excluded.reference_es ELSE segments.reference_es END,
                    template_group=excluded.template_group,
                    template_numbers_json=excluded.template_numbers_json,
                    is_active_mission=excluded.is_active_mission,
                    target_es=CASE WHEN segments.target_es = '' THEN excluded.target_es ELSE segments.target_es END,
                    status=CASE WHEN segments.status = 'pending' AND excluded.status != 'pending' THEN excluded.status ELSE segments.status END
                """,
                (
                    project_id,
                    seg["category"],
                    seg["file_rel_path"],
                    seg["entry_index"],
                    seg["entry_key"],
                    seg["source_en"],
                    seg["reference_es"],
                    seg["target_es"],
                    seg["status"],
                    seg["register_hint"],
                    t_group,
                    t_nums,
                    seg["is_active_mission"],
                    now,
                ),
            )

        # Update active mission title on project if found in Titles.str
        if active_miss > 0:
            t_row = conn.execute(
                """
                SELECT source_en FROM segments
                WHERE project_id = ? AND category = 'titles' AND LOWER(entry_key) = ?
                """,
                (project_id, f"title_{active_miss}"),
            ).fetchone()
            if t_row and t_row["source_en"].strip():
                conn.execute(
                    "UPDATE projects SET title = ? WHERE id = ?",
                    (f"{t_row['source_en'].strip()} ({fm_dir.name})", project_id),
                )

        # Scan custom Audio & Briefing Video assets (`Movies/` and `snd/`)
        _scan_media_assets(conn, project_id, fm_dir, now)

        conn.commit()
        return get_project_summary(project_id, conn=conn)
    finally:
        conn.close()


def _parse_srt_cues(raw: bytes, source_hint: str = "") -> list[dict[str, Any]]:
    """Parse `.srt` subtitle file (including Thief-MXP-ES legacy encoding) into cue dicts."""
    text, _ = decode_thief_bytes(raw, source_hint=source_hint)
    blocks = re.split(r"\r?\n\s*\r?\n", text.strip())
    out: list[dict[str, Any]] = []

    def _to_ms(ts: str) -> int:
        m = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)", ts.strip())
        if not m:
            return 0
        h, mn, s, ms = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4).ljust(3, "0")[:3])
        return ((h * 3600 + mn * 60 + s) * 1000) + ms

    for blk in blocks:
        lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
        if not lines:
            continue
        ts_idx = next((i for i, ln in enumerate(lines) if "-->" in ln), -1)
        if ts_idx < 0:
            continue
        parts = lines[ts_idx].split("-->")
        if len(parts) != 2:
            continue
        start_ms = _to_ms(parts[0])
        end_ms = _to_ms(parts[1])
        length_ms = max(500, end_ms - start_ms)
        cue_text = "\n".join(lines[ts_idx + 1 :]).strip()
        if cue_text:
            out.append({"time_ms": start_ms, "length_ms": length_ms, "text": cue_text})
    return out


def _load_existing_movie_cues(fm_dir: pathlib.Path, movie_stem: str) -> list[dict[str, Any]]:
    """Pre-load existing `.sub` or `.srt` subtitles for a cutscene (`B01.avi` -> `B01.sub` / `B01.srt`)."""
    subs_dir = fm_dir / "subtitles"
    if not subs_dir.exists():
        return []

    def _find_lines(lang_sub: str) -> list[dict[str, Any]]:
        ldir = subs_dir / lang_sub
        if not ldir.exists():
            return []
        target_stem = movie_stem.lower()
        for ext, is_sub in ((".sub", True), (".srt", False)):
            for p in ldir.iterdir():
                if p.is_file() and p.stem.lower() == target_stem and p.suffix.lower() == ext:
                    raw = p.read_bytes()
                    if is_sub:
                        ps = parse_sub_bytes(raw, source_hint=lang_sub)
                        return [
                            {"time_ms": ln.time_ms, "length_ms": ln.length_ms, "text": ln.text}
                            for ln in ps.lines
                        ]
                    return _parse_srt_cues(raw, source_hint=lang_sub)
        return []

    sp_lines = _find_lines("spanish")
    en_lines = _find_lines("english")

    # Note: in Thief 1 MXPack, subtitles/english/B01.sub sometimes holds Spanish!
    if not sp_lines and en_lines:
        # Check if `subtitles/english/` looks Spanish (common in T1 MXPack)
        eng_file = next(
            (p for p in (subs_dir / "english").iterdir() if p.is_file() and p.stem.lower() == movie_stem.lower()),
            None,
        )
        if eng_file:
            _, enc = decode_thief_bytes(eng_file.read_bytes(), source_hint="english")
            if enc == "thief-mxp-es":
                sp_lines = en_lines
                en_lines = []

    if not sp_lines and not en_lines:
        return []

    cues: list[dict[str, Any]] = []
    if sp_lines:
        for i, sp in enumerate(sp_lines):
            en_text = ""
            if i < len(en_lines) and abs(en_lines[i]["time_ms"] - sp["time_ms"]) <= 4000:
                en_text = en_lines[i]["text"]
            cues.append(
                {
                    "time_ms": sp["time_ms"],
                    "length_ms": sp["length_ms"],
                    "text_en": en_text,
                    "text_es": sp["text"],
                    "needs_review": False,
                    "note": "",
                }
            )
    else:
        for en in en_lines:
            cues.append(
                {
                    "time_ms": en["time_ms"],
                    "length_ms": en["length_ms"],
                    "text_en": en["text"],
                    "text_es": "",
                    "needs_review": False,
                    "note": "",
                }
            )
    return cues


def _scan_media_assets(conn, project_id: int, fm_dir: pathlib.Path, now: str) -> None:
    """Register Movies (briefings/cutscenes) and custom speech audio files in `snd/`."""
    # 1. Movies (deduplicate case-insensitive paths on Windows)
    seen_movie_dirs: set[str] = set()
    for mov_dir_name in ("Movies", "movies", "cutscenes"):
        mdir = fm_dir / mov_dir_name
        if mdir.exists():
            real_key = str(mdir.resolve()).lower()
            if real_key in seen_movie_dirs:
                continue
            seen_movie_dirs.add(real_key)
            for mf in sorted(mdir.iterdir()):
                if mf.is_file() and mf.suffix.lower() in (".avi", ".mp4", ".wmv", ".mpg", ".mkv"):
                    rel = mf.relative_to(fm_dir).as_posix()
                    existing_cues = _load_existing_movie_cues(fm_dir, mf.stem)
                    cues_json = json.dumps(existing_cues, ensure_ascii=False) if existing_cues else "[]"
                    has_cues = 1 if existing_cues else 0
                    status = "approved" if existing_cues else "pending"
                    conn.execute(
                        """
                        INSERT INTO media_assets(
                            project_id, asset_kind, rel_path, sound_id, speaker_hint,
                            transcribed, cues_json, status, updated_at
                        )
                        VALUES (?, 'movie', ?, ?, 'Briefing / Cinemática', ?, ?, ?, ?)
                        ON CONFLICT(project_id, rel_path) DO UPDATE SET
                            transcribed=CASE WHEN media_assets.transcribed = 0 AND excluded.transcribed = 1 THEN 1 ELSE media_assets.transcribed END,
                            cues_json=CASE WHEN media_assets.cues_json = '[]' AND excluded.cues_json != '[]' THEN excluded.cues_json ELSE media_assets.cues_json END,
                            status=CASE WHEN media_assets.status = 'pending' AND excluded.status != 'pending' THEN excluded.status ELSE media_assets.status END
                        """,
                        (project_id, rel, f"movie/{mf.stem.lower()}", has_cues, cues_json, status, now),
                    )

    # 2. Custom Speech in snd/
    sdir = fm_dir / "snd"
    if not sdir.exists():
        return

    for sf in sorted(sdir.rglob("*")):
        if not sf.is_file() or sf.suffix.lower() not in (".wav", ".ogg", ".mp3"):
            continue
        rel_parts = [p.lower() for p in sf.relative_to(sdir).parts[:-1]]
        if any(p in SFX_SKIP_DIRS for p in rel_parts):
            continue

        rel = sf.relative_to(fm_dir).as_posix()
        stem = sf.stem
        # Classify player voice vs narrative custom convo vs large guard bark bank
        if any("garrett" in p or "player" in p for p in rel_parts) or stem.lower().startswith(("gar", "gold")):
            kind = "player_voice"
            speaker = "Garrett"
        elif any(p.startswith(("guard", "sg", "cop", "mech", "ham", "pagan")) for p in rel_parts):
            kind = "bark_bank"
            speaker = rel_parts[0].upper() if rel_parts else "NPC"
        else:
            # Skip huge ambient music loops (> 600KB in root snd like metalp1.ogg) if clearly music
            if sf.stat().st_size > 650_000 and stem.lower().startswith(("amb", "mus", "metalp")):
                continue
            kind = "custom_convo"
            speaker = "Diálogo / Evento"

        conn.execute(
            """
            INSERT INTO media_assets(project_id, asset_kind, rel_path, sound_id, speaker_hint, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(project_id, rel_path) DO NOTHING
            """,
            (project_id, kind, rel, stem, speaker, now),
        )


def _read_base_game_ref_bytes(game_dir: pathlib.Path, rel_path: str) -> bytes:
    """For base games, read from `_backup_original_es` if backed up, otherwise from disk."""
    bak = game_dir / BASE_GAME_BACKUP_DIR_NAME / rel_path
    if bak.exists():
        return bak.read_bytes()
    return (game_dir / rel_path).read_bytes()


def import_base_game(game: str = "T2") -> dict[str, Any]:
    """
    Import Thief 1 (`T1`) or Thief 2 (`T2`) original campaign directly from MXPack-Thief:
    - Extracts original English from `RES/*.crf` (and `subtitles/english/` in T1) into `source_en`.
    - Extracts existing Spanish translation from the game directory into `reference_es`.
    - Works non-destructively on the game folder itself using `_backup_original_es/` on export!
    """
    ensure_corpus_indexed(force=False)
    settings = get_settings()

    if game.upper() == "T1":
        game_code = "T1"
        slug = "base-game-t1"
        title = "Thief: The Dark Project / Gold (Juego Original)"
    else:
        game_code = "T2"
        slug = "base-game-t2"
        title = "Thief II: The Metal Age (Juego Original)"

    gdir = resolve_game_dir(game_code, settings)
    if not gdir or not gdir.exists():
        raise FileNotFoundError(
            f"No se encontró la carpeta del juego original ({game_code}). Configurala en Ajustes → Carpetas de Thief."
        )

    conn = get_conn()
    try:
        now = utc_now_iso()
        conn.execute(
            """
            INSERT INTO projects(slug, title, game, project_kind, fm_path, archive_path, active_miss_num, readme_excerpt, created_at, updated_at)
            VALUES (?, ?, ?, 'base_game', ?, '', 0, ?, ?, ?)
            ON CONFLICT(slug) DO UPDATE SET
                fm_path=excluded.fm_path,
                project_kind='base_game',
                updated_at=excluded.updated_at
            """,
            (
                slug,
                title,
                game_code,
                str(gdir),
                f"Campaña oficial de {title}. Traducción argentina basada en los textos originales en inglés (RES/*.crf) comparados con la traducción al español ya instalada en el juego.",
                now,
                now,
            ),
        )
        project_id = conn.execute("SELECT id FROM projects WHERE slug = ?", (slug,)).fetchone()["id"]

        rows_to_upsert: list[tuple] = []

        if game_code == "T2":
            en_strings = _read_crf_str_map(gdir / "RES" / "strings.crf")
            en_books = _read_crf_str_map(gdir / "RES" / "books.crf")
            en_intr = _read_crf_str_map(gdir / "RES" / "intrface.crf")

            # 1. T2 Strings (`strings/spanish/*.STR`)
            sp_str_dir = gdir / "strings" / "spanish"
            if sp_str_dir.exists():
                for sp_file in sorted(sp_str_dir.glob("*.STR")):
                    rel = sp_file.relative_to(gdir).as_posix()
                    fid = sp_file.name.lower()
                    cat = "titles" if fid == "titles.str" else "objects"
                    parsed_es = parse_str_bytes(_read_base_game_ref_bytes(gdir, rel), filename=sp_file.name, source_hint="spanish")
                    for idx, e in enumerate(parsed_es.entries):
                        if not e.translatable:
                            continue
                        en_val = en_strings.get((fid, e.key.lower()), "") or e.value
                        rows_to_upsert.append(
                            (project_id, cat, rel, idx, e.key, en_val, e.value, infer_register_hint(cat, rel, en_val), now)
                        )

            # 2. T2 Mission Goals (`intrface/miss*/spanish/goals.str`)
            if (gdir / "intrface").exists():
                for sp_goal in sorted((gdir / "intrface").glob("miss*/spanish/*.str")):
                    rel = sp_goal.relative_to(gdir).as_posix()
                    miss_name = sp_goal.parent.parent.name.lower()
                    fid = f"{miss_name}/{sp_goal.name.lower()}"
                    cat = "goals" if sp_goal.name.lower() == "goals.str" else "objects"
                    parsed_es = parse_str_bytes(_read_base_game_ref_bytes(gdir, rel), filename=sp_goal.name, source_hint="spanish")
                    for idx, e in enumerate(parsed_es.entries):
                        if not e.translatable:
                            continue
                        en_val = en_intr.get((fid, e.key.lower()), "") or e.value
                        rows_to_upsert.append(
                            (project_id, cat, rel, idx, e.key, en_val, e.value, infer_register_hint(cat, rel, en_val), now)
                        )

            # 3. T2 Books (`books/spanish/*.STR`)
            sp_books = gdir / "books" / "spanish"
            if sp_books.exists():
                for sp_file in sorted(sp_books.glob("*.STR")):
                    rel = sp_file.relative_to(gdir).as_posix()
                    fid = sp_file.name.lower()
                    parsed_es = parse_str_bytes(_read_base_game_ref_bytes(gdir, rel), filename=sp_file.name, source_hint="spanish")
                    for idx, e in enumerate(parsed_es.entries):
                        if not e.translatable:
                            continue
                        en_val = en_books.get((fid, e.key.lower()), "") or e.value
                        rows_to_upsert.append(
                            (project_id, "books", rel, idx, e.key, en_val, e.value, infer_register_hint("books", rel, en_val), now)
                        )

            # 4. T2 Subtitles (`subtitles/spanish/*.sub`)
            sp_subs = gdir / "subtitles" / "spanish"
            if sp_subs.exists():
                for sf in sorted(sp_subs.glob("*.sub")):
                    rel = sf.relative_to(gdir).as_posix()
                    ps = parse_sub_bytes(_read_base_game_ref_bytes(gdir, rel), source_hint="spanish")
                    for idx, ln in enumerate(ps.lines):
                        skey = f"{ln.sound_id}#{ln.sub_index}"
                        reg = "garrett" if ln.sub_type == "player" else "thief_street"
                        rows_to_upsert.append(
                            (project_id, "subtitles", rel, idx, skey, ln.text, ln.text, reg, now)
                        )

        else:
            # Thief 1 / Gold: English in RES/*.crf + tgpatch/*.crf + subtitles/english/*.sub
            en_strings = _read_crf_str_map(gdir / "RES" / "strings.crf")
            en_strings.update(_read_crf_str_map(gdir / "tgpatch" / "strings.crf"))
            en_intr = _read_crf_str_map(gdir / "RES" / "intrface.crf")
            en_intr.update(_read_crf_str_map(gdir / "tgpatch" / "intrface.crf"))
            en_books = _read_crf_str_map(gdir / "RES" / "books.crf")
            en_books.update(_read_crf_str_map(gdir / "tgpatch" / "books.crf"))

            # 1. T1 Strings (`strings/english/*.str` & `strings/spanish/*.str` or fallback RES/strings.crf)
            str_candidates: list[pathlib.Path] = []
            for lang_folder in ("spanish", "english"):
                cand_dir = gdir / "strings" / lang_folder
                if cand_dir.exists():
                    found = [
                        p
                        for p in sorted(cand_dir.iterdir(), key=lambda x: x.name.lower())
                        if p.is_file() and p.suffix.lower() == ".str"
                    ]
                    if found:
                        str_candidates = found
                        break
            if str_candidates:
                for sp_file in str_candidates:
                    fid = sp_file.name.lower()
                    if fid in ("missflag.str", "playcmd.str"):
                        continue
                    rel = sp_file.relative_to(gdir).as_posix()
                    cat = "titles" if fid == "titles.str" else "objects"
                    parsed_es = parse_str_bytes(_read_base_game_ref_bytes(gdir, rel), filename=sp_file.name)
                    for idx, e in enumerate(parsed_es.entries):
                        if not e.translatable:
                            continue
                        en_val = en_strings.get((fid, e.key.lower()), "") or e.value
                        ref_val = e.value if (parsed_es.detected_encoding == "thief-mxp-es" or e.value != en_val) else ""
                        rows_to_upsert.append(
                            (project_id, cat, rel, idx, e.key, en_val, ref_val, infer_register_hint(cat, rel, en_val), now)
                        )
            elif en_strings:
                by_fid: dict[str, list[tuple[str, str]]] = {}
                for (fid, k_low), val in sorted(en_strings.items()):
                    if fid in ("missflag.str", "playcmd.str") or "/" in fid:
                        continue
                    by_fid.setdefault(fid, []).append((k_low, val))
                for fid, items in by_fid.items():
                    rel = f"strings/english/{fid}"
                    cat = "titles" if fid == "titles.str" else "objects"
                    for idx, (k_low, en_val) in enumerate(items):
                        rows_to_upsert.append(
                            (project_id, cat, rel, idx, k_low, en_val, "", infer_register_hint(cat, rel, en_val), now)
                        )

            # 2. T1 Mission Goals (`intrface/miss*/spanish|english/goals.str` or fallback RES/intrface.crf)
            goal_files: list[pathlib.Path] = []
            if (gdir / "intrface").exists():
                for p in sorted((gdir / "intrface").rglob("*"), key=lambda x: x.as_posix().lower()):
                    if not p.is_file() or p.suffix.lower() != ".str":
                        continue
                    parts_low = [pt.lower() for pt in p.relative_to(gdir / "intrface").parts]
                    if len(parts_low) >= 3 and parts_low[0].startswith("miss") and parts_low[-1] == "goals.str":
                        goal_files.append(p)
                # Prefer spanish over english if both exist for same mission
                by_miss_goal: dict[str, pathlib.Path] = {}
                for gp in goal_files:
                    parts_low = [pt.lower() for pt in gp.relative_to(gdir / "intrface").parts]
                    mkey = parts_low[0]
                    if mkey not in by_miss_goal or "spanish" in parts_low:
                        by_miss_goal[mkey] = gp
                goal_files = [by_miss_goal[k] for k in sorted(by_miss_goal.keys())]

            if goal_files:
                for sp_goal in goal_files:
                    rel = sp_goal.relative_to(gdir).as_posix()
                    miss_name = sp_goal.relative_to(gdir / "intrface").parts[0].lower()
                    fid = f"{miss_name}/goals.str"
                    parsed_es = parse_str_bytes(_read_base_game_ref_bytes(gdir, rel), filename=sp_goal.name)
                    for idx, e in enumerate(parsed_es.entries):
                        if not e.translatable:
                            continue
                        en_val = en_intr.get((fid, e.key.lower()), "") or e.value
                        ref_val = e.value if (parsed_es.detected_encoding == "thief-mxp-es" or e.value != en_val) else ""
                        rows_to_upsert.append(
                            (project_id, "goals", rel, idx, e.key, en_val, ref_val, infer_register_hint("goals", rel, en_val), now)
                        )
            elif en_intr:
                by_gfid: dict[str, list[tuple[str, str]]] = {}
                for (fid, k_low), val in sorted(en_intr.items()):
                    if fid.endswith("/goals.str"):
                        by_gfid.setdefault(fid, []).append((k_low, val))
                for fid, items in by_gfid.items():
                    miss_name = fid.split("/", 1)[0]
                    rel = f"intrface/{miss_name}/english/goals.str"
                    for idx, (k_low, en_val) in enumerate(items):
                        rows_to_upsert.append(
                            (project_id, "goals", rel, idx, k_low, en_val, "", infer_register_hint("goals", rel, en_val), now)
                        )

            # 3. T1 Books (`books/spanish|english/*.STR` or fallback RES/books.crf)
            book_files: list[pathlib.Path] = []
            for lang_folder in ("spanish", "english"):
                bdir = gdir / "books" / lang_folder
                if bdir.exists():
                    found_b = [
                        p
                        for p in sorted(bdir.iterdir(), key=lambda x: x.name.lower())
                        if p.is_file() and p.suffix.lower() == ".str"
                    ]
                    if found_b:
                        book_files = found_b
                        break
            if book_files:
                for sp_file in book_files:
                    rel = sp_file.relative_to(gdir).as_posix()
                    fid = sp_file.name.lower()
                    raw = _read_base_game_ref_bytes(gdir, rel)
                    parsed_es = parse_str_bytes(raw, filename=sp_file.name)
                    for idx, e in enumerate(parsed_es.entries):
                        if not e.translatable:
                            continue
                        en_val = en_books.get((fid, e.key.lower()), "") or e.value
                        ref_val = e.value if (parsed_es.detected_encoding == "thief-mxp-es" or e.value != en_val) else ""
                        rows_to_upsert.append(
                            (project_id, "books", rel, idx, e.key, en_val, ref_val, infer_register_hint("books", rel, en_val), now)
                        )
            elif en_books:
                by_bfid: dict[str, list[tuple[str, str]]] = {}
                for (fid, k_low), val in sorted(en_books.items()):
                    by_bfid.setdefault(fid, []).append((k_low, val))
                for fid, items in by_bfid.items():
                    rel = f"books/english/{fid}"
                    for idx, (k_low, en_val) in enumerate(items):
                        rows_to_upsert.append(
                            (project_id, "books", rel, idx, k_low, en_val, "", infer_register_hint("books", rel, en_val), now)
                        )

            # 4. T1 Subtitles (`subtitles/english/*.sub` <-> `subtitles/spanish/*.sub`)
            en_sub_map: dict[str, str] = {}
            if (gdir / "subtitles" / "english").exists():
                for sf in (gdir / "subtitles" / "english").glob("*.sub"):
                    ps_en = parse_sub_bytes(sf.read_bytes(), source_hint="english")
                    for ln in ps_en.lines:
                        en_sub_map[f"{ln.sound_id.lower()}#{ln.sub_index}"] = ln.text

            if (gdir / "subtitles" / "spanish").exists():
                for sf in sorted((gdir / "subtitles" / "spanish").glob("*.sub")):
                    rel = sf.relative_to(gdir).as_posix()
                    ps_es = parse_sub_bytes(_read_base_game_ref_bytes(gdir, rel), source_hint="spanish")
                    for idx, ln in enumerate(ps_es.lines):
                        skey = f"{ln.sound_id}#{ln.sub_index}"
                        en_val = en_sub_map.get(skey.lower(), "") or ln.text
                        reg = "garrett" if ln.sub_type == "player" else "thief_street"
                        rows_to_upsert.append(
                            (project_id, "subtitles", rel, idx, skey, en_val, ln.text, reg, now)
                        )

        conn.executemany(
            """
            INSERT INTO segments(
                project_id, category, file_rel_path, entry_index, entry_key,
                source_en, reference_es, target_es, status, register_hint,
                is_active_mission, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, '', 'pending', ?, 1, ?)
            ON CONFLICT(project_id, file_rel_path, entry_index, entry_key) DO UPDATE SET
                source_en=excluded.source_en,
                reference_es=CASE WHEN excluded.reference_es != '' THEN excluded.reference_es ELSE segments.reference_es END
            """,
            rows_to_upsert,
        )
        # Discover cutscenes (`Movies/*.avi`) & custom voices (`snd/**`) for Base Games too!
        _scan_media_assets(conn, project_id, gdir, now)
        conn.commit()
        return get_project_summary(project_id, conn=conn)
    finally:
        conn.close()


def get_project_summary(project_id: int, conn=None) -> dict[str, Any]:
    own = conn is None
    c = conn or get_conn()
    try:
        proj = c.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj:
            raise ValueError(f"Proyecto {project_id} no encontrado.")
        pdict = dict(proj)
        fm_dir = pathlib.Path(pdict["fm_path"])
        bak_name = BASE_GAME_BACKUP_DIR_NAME if pdict.get("project_kind") == "base_game" else BACKUP_DIR_NAME
        pdict["has_backup"] = (fm_dir / bak_name).exists()

        stats_rows = c.execute(
            """
            SELECT
                category,
                status,
                needs_review,
                is_active_mission,
                COUNT(*) AS cnt
            FROM segments
            WHERE project_id = ?
              AND is_active_mission = 1
              AND NOT (category = 'subtitles' AND LOWER(entry_key) LIKE 'movie/%')
            GROUP BY category, status, needs_review, is_active_mission
            """,
            (project_id,),
        ).fetchall()

        totals = {
            "total": 0,
            "active_total": 0,
            "pending": 0,
            "base_match": 0,
            "ai_draft": 0,
            "needs_review": 0,
            "approved": 0,
            "by_category": {},
        }
        for r in stats_rows:
            cnt = r["cnt"]
            cat = r["category"]
            st = r["status"]
            nr = r["needs_review"]
            totals["total"] += cnt
            if r["is_active_mission"]:
                totals["active_total"] += cnt
            totals["by_category"].setdefault(
                cat, {"total": 0, "pending": 0, "needs_review": 0, "done": 0}
            )
            totals["by_category"][cat]["total"] += cnt
            if nr:
                totals["needs_review"] += cnt
                totals["by_category"][cat]["needs_review"] += cnt
            if st == "pending":
                totals["pending"] += cnt
                totals["by_category"][cat]["pending"] += cnt
            elif st == "base_match":
                totals["base_match"] += cnt
                totals["by_category"][cat]["done"] += cnt
            elif st == "ai_draft":
                totals["ai_draft"] += cnt
                totals["by_category"][cat]["done"] += cnt
            elif st == "needs_review":
                pass
            elif st == "approved":
                totals["approved"] += cnt
                totals["by_category"][cat]["done"] += cnt

        media_counts = {
            r["asset_kind"]: {"total": r["cnt"], "transcribed": r["done"]}
            for r in c.execute(
                """
                SELECT asset_kind, COUNT(*) AS cnt, SUM(transcribed) AS done
                FROM media_assets WHERE project_id = ? GROUP BY asset_kind
                """,
                (project_id,),
            ).fetchall()
        }
        pdict["stats"] = totals
        pdict["media_counts"] = media_counts
        return pdict
    finally:
        if own:
            c.close()


def propagate_template_group(
    conn,
    project_id: int,
    donor_segment_id: int,
    template_group: str,
    donor_target_es: str,
    donor_status: str,
    donor_needs_review: int,
    donor_flags_json: str,
) -> int:
    """Propagate a translation across all sibling files in a randomized code template group!"""
    if not template_group:
        return 0
    donor_row = conn.execute(
        "SELECT template_numbers_json FROM segments WHERE id = ?", (donor_segment_id,)
    ).fetchone()
    if not donor_row:
        return 0
    donor_nums = json.loads(donor_row["template_numbers_json"] or "[]")
    siblings = conn.execute(
        """
        SELECT id, template_numbers_json FROM segments
        WHERE project_id = ? AND template_group = ? AND id != ?
        """,
        (project_id, template_group, donor_segment_id),
    ).fetchall()
    now = utc_now_iso()
    updated = 0
    for sib in siblings:
        sib_nums = json.loads(sib["template_numbers_json"] or "[]")
        adapted_es = apply_template_numbers(donor_target_es, donor_nums, sib_nums)
        conn.execute(
            """
            UPDATE segments
            SET target_es = ?, status = ?, needs_review = ?, review_flags_json = ?, updated_at = ?
            WHERE id = ?
            """,
            (adapted_es, donor_status, donor_needs_review, donor_flags_json, now, sib["id"]),
        )
        updated += 1
    return updated


def prepare_playable_media(project_id: int, media_id: int) -> tuple[pathlib.Path, str]:
    """
    Return `(file_path, mime_type)` for browser playback of an FM audio/video asset.
    Automatically converts `.avi`/`.wmv` movies to cached browser-compatible `.mp4` via AngelLoader's `ffmpeg.exe`!
    """
    conn = get_conn()
    try:
        proj = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        asset = conn.execute(
            "SELECT * FROM media_assets WHERE id = ? AND project_id = ?", (media_id, project_id)
        ).fetchone()
        if not proj or not asset:
            raise FileNotFoundError("Recurso multimedia no encontrado.")
        src = pathlib.Path(proj["fm_path"]) / asset["rel_path"]
        if not src.exists():
            raise FileNotFoundError(f"Archivo no encontrado en disco: {src}")

        ext = src.suffix.lower()
        if ext == ".wav":
            return src, "audio/wav"
        if ext == ".ogg":
            return src, "audio/ogg"
        if ext == ".mp3":
            return src, "audio/mpeg"
        if ext == ".mp4":
            return src, "video/mp4"

        # Transcode .avi / .wmv / .mpg -> cached H.264/AAC .mp4 for instant browser playback!
        settings = get_settings(conn)
        _, ffmpeg = get_tool_paths(settings.get("mxpack_path", ""), need_video=True)
        if not ffmpeg:
            raise RuntimeError(
                "No se encontró ffmpeg con soporte de video (instalá imageio-ffmpeg o ffmpeg en el sistema)."
            )

        cached_mp4 = MEDIA_CACHE_DIR / f"proj{project_id}_media{media_id}_{src.stem}.mp4"
        if not cached_mp4.exists() or cached_mp4.stat().st_size == 0:
            try:
                subprocess.run(
                    [
                        str(ffmpeg),
                        "-y",
                        "-i",
                        str(src),
                        "-c:v",
                        "libx264",
                        "-preset",
                        "ultrafast",
                        "-pix_fmt",
                        "yuv420p",
                        "-c:a",
                        "aac",
                        "-b:a",
                        "128k",
                        "-movflags",
                        "+faststart",
                        str(cached_mp4),
                    ],
                    check=True,
                    capture_output=True,
                )
            except subprocess.CalledProcessError as exc:
                err_txt = (exc.stderr or b"").decode("utf-8", errors="replace")[-600:]
                log_error("prepare_playable_media", exc, {"src": str(src), "ffmpeg": str(ffmpeg), "stderr": err_txt})
                raise RuntimeError(f"Error al convertir video {src.name} a MP4: {err_txt}") from exc
        return cached_mp4, "video/mp4"
    finally:
        conn.close()


def extract_audio_for_gemini(project_id: int, media_id: int) -> tuple[pathlib.Path, str]:
    """Extract lightweight mono 16kHz `.mp3` or `.wav` from any video/audio file for Gemini Multimodal transcription."""
    conn = get_conn()
    try:
        proj = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        asset = conn.execute(
            "SELECT * FROM media_assets WHERE id = ? AND project_id = ?", (media_id, project_id)
        ).fetchone()
        if not proj or not asset:
            raise FileNotFoundError("Recurso multimedia no encontrado.")
        src = pathlib.Path(proj["fm_path"]) / asset["rel_path"]
        ext = src.suffix.lower()
        if ext in (".wav", ".ogg", ".mp3") and src.stat().st_size < 12_000_000:
            mime = {".wav": "audio/wav", ".ogg": "audio/ogg", ".mp3": "audio/mp3"}[ext]
            return src, mime

        settings = get_settings(conn)
        _, ffmpeg = get_tool_paths(
            settings.get("mxpack_path", ""),
            need_video=(ext not in (".wav", ".ogg", ".mp3")),
        )
        if not ffmpeg:
            raise RuntimeError("No se encontró ffmpeg para extraer el audio del video.")

        cached_mp3 = MEDIA_CACHE_DIR / f"proj{project_id}_media{media_id}_gemini.mp3"
        if not cached_mp3.exists() or cached_mp3.stat().st_size == 0:
            subprocess.run(
                [
                    str(ffmpeg),
                    "-y",
                    "-i",
                    str(src),
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    "-b:a",
                    "64k",
                    str(cached_mp3),
                ],
                check=True,
                capture_output=True,
            )
        return cached_mp3, "audio/mp3"
    finally:
        conn.close()


def validate_project_before_export(project_id: int) -> dict[str, Any]:
    """Run gameplay & Dark Engine integrity checks across all translated segments in a project."""
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT id, category, file_rel_path, entry_key, source_en, target_es, status, needs_review, is_active_mission
            FROM segments WHERE project_id = ?
            """,
            (project_id,),
        ).fetchall()

        errors: list[dict] = []
        warnings: list[dict] = []
        needs_review_count = 0
        untranslated_active = 0

        for r in rows:
            if r["needs_review"]:
                needs_review_count += 1
            if not r["target_es"].strip():
                if r["is_active_mission"]:
                    untranslated_active += 1
                continue

            issues = validate_segment_gameplay(
                source_en=r["source_en"],
                target_es=r["target_es"],
                category=r["category"],
                key=r["entry_key"],
            )
            for iss in issues:
                item = {
                    "segment_id": r["id"],
                    "file_rel_path": r["file_rel_path"],
                    "entry_key": r["entry_key"],
                    **iss,
                }
                if iss["level"] == "error":
                    errors.append(item)
                else:
                    warnings.append(item)

        return {
            "ok": len(errors) == 0,
            "errors": errors,
            "warnings": warnings,
            "needs_review_count": needs_review_count,
            "untranslated_active": untranslated_active,
        }
    finally:
        conn.close()


def _localized_spanish_rel_path(rel_path: str) -> str:
    """
    Compute the NewDark `spanish` subfolder counterpart for a relative FM path:
    - `books/thief.str` -> `books/spanish/thief.str`
    - `books/english/thief.str` -> `books/spanish/thief.str`
    - `strings/OBJNAMES.STR` -> `strings/spanish/OBJNAMES.STR`
    - `intrface/miss17/english/goals.str` -> `intrface/miss17/spanish/goals.str`
    - `subtitles/english/foo.sub` -> `subtitles/spanish/foo.sub`
    """
    parts = rel_path.replace("\\", "/").split("/")
    lower_parts = [p.lower() for p in parts]
    if "english" in lower_parts:
        idx = lower_parts.index("english")
        parts[idx] = "spanish"
        return "/".join(parts)
    if len(parts) >= 2 and lower_parts[0] in ("books", "strings", "subtitles"):
        return f"{parts[0]}/spanish/" + "/".join(parts[1:])
    return rel_path


def get_project_exports_dir(proj: Any) -> pathlib.Path:
    """
    Resolve export directory from persistent SQLite settings:
    - If `export_custom_path` is set, use that exact folder.
    - Otherwise, use `<original_mission_parent>/<export_subfolder_name>` (default `_TraduExport`).
    """
    settings = get_settings()
    custom = (settings.get("export_custom_path") or "").strip()
    if custom:
        return pathlib.Path(custom)
    subfolder = (settings.get("export_subfolder_name") or "_TraduExport").strip() or "_TraduExport"
    arch = (proj["archive_path"] or "").strip() if proj["archive_path"] else ""
    if arch:
        return pathlib.Path(arch).parent / subfolder
    return pathlib.Path(proj["fm_path"]).parent / subfolder


def export_project_to_fm(
    project_id: int,
    overlay_active_paths: bool = True,
    build_zip_package: bool = False,
    package_format: str = "none",
) -> dict[str, Any]:
    """
    Compile translated segments & generated audio/movie subtitles into exact `Thief-MXP-ES`
    binary files inside the FM directory (creating `_backup_original_en` first!), and optionally
    build a standalone `[ES-AR].7z` or `[ES-AR].zip` FM archive for AngelLoader!
    """
    conn = get_conn()
    try:
        proj = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj:
            raise ValueError("Proyecto no encontrado.")
        fm_dir = pathlib.Path(proj["fm_path"])
        if not fm_dir.exists():
            raise FileNotFoundError(f"No existe el directorio de la FM: {fm_dir}")

        seg_rows = conn.execute(
            """
            SELECT category, file_rel_path, entry_index, entry_key, target_es
            FROM segments
            WHERE project_id = ? AND target_es != ''
            ORDER BY file_rel_path, entry_index
            """,
            (project_id,),
        ).fetchall()

        from .replacements import apply_replacement_rules, list_replacement_rules
        active_replacements = list_replacement_rules(conn=conn, only_enabled=True)

        by_file: dict[str, tuple[str, dict[str, str]]] = {}
        for r in seg_rows:
            rel = r["file_rel_path"]
            cat = r["category"]
            if rel not in by_file:
                by_file[rel] = (cat, {})
            tuned_es = apply_replacement_rules(r["target_es"], rules=active_replacements, category=cat)
            if cat == "subtitles":
                by_file[rel][1][r["entry_key"]] = tuned_es
            else:
                by_file[rel][1][f"{r['entry_index']}:{r['entry_key']}"] = tuned_es
                by_file[rel][1][r["entry_key"]] = tuned_es

        written_files: list[str] = []
        is_base_game = (proj["project_kind"] or "fm") == "base_game"
        active_backup_dir = BASE_GAME_BACKUP_DIR_NAME if is_base_game else BACKUP_DIR_NAME

        for rel_path, (cat, trans_map) in by_file.items():
            if cat == "scripts":
                continue
            orig_bytes = (
                _read_base_game_ref_bytes(fm_dir, rel_path)
                if is_base_game
                else _read_original_bytes(fm_dir, rel_path)
            )

            # Backup original file once before ever touching it
            orig_on_disk = fm_dir / rel_path
            backup_target = fm_dir / active_backup_dir / rel_path
            if orig_on_disk.exists() and not backup_target.exists():
                backup_target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(orig_on_disk, backup_target)

            if cat == "subtitles":
                parsed_sub = parse_sub_bytes(orig_bytes, source_hint="spanish" if is_base_game else "english")
                compiled_bytes = rebuild_sub_bytes(parsed_sub, trans_map)
            else:
                target_kind: TargetKind = "book" if cat == "books" else "ui"
                parsed_str = parse_str_bytes(
                    orig_bytes, filename=rel_path, source_hint="spanish" if is_base_game else "english"
                )
                compiled_bytes = rebuild_str_bytes(parsed_str, trans_map, target_kind=target_kind)

            if is_base_game:
                # For base games, write directly to the exact override path (never modifying RES/*.crf)
                orig_on_disk.parent.mkdir(parents=True, exist_ok=True)
                orig_on_disk.write_bytes(compiled_bytes)
                written_files.append(rel_path)
                continue

            # 1. Always write NewDark localized `spanish/` counterpart for FMs
            sp_rel = _localized_spanish_rel_path(rel_path)
            sp_full = fm_dir / sp_rel
            sp_full.parent.mkdir(parents=True, exist_ok=True)
            sp_full.write_bytes(compiled_bytes)
            written_files.append(sp_rel)

            # Copy sibling goal background art (`page000.png`/`.pcx`) into `intrface/missX/spanish/`
            if cat == "goals" and orig_on_disk.parent.exists():
                for art in orig_on_disk.parent.iterdir():
                    if art.is_file() and art.suffix.lower() in (".png", ".pcx", ".tga", ".cel"):
                        dst_art = sp_full.parent / art.name
                        if not dst_art.exists():
                            shutil.copy2(art, dst_art)

            # 2. If `overlay_active_paths` is enabled, also write to original path so T1 (`language english`)
            # and root-folder overrides always display Spanish with zero config friction!
            if overlay_active_paths and sp_rel.lower() != rel_path.lower():
                orig_on_disk.parent.mkdir(parents=True, exist_ok=True)
                orig_on_disk.write_bytes(compiled_bytes)
                written_files.append(rel_path)

        # 3. Compile any AI-transcribed & translated Audio/Movie cues into `subtitles/spanish/fm_generated_es.sub`!
        media_rows = conn.execute(
            """
            SELECT asset_kind, sound_id, speaker_hint, cues_json
            FROM media_assets
            WHERE project_id = ? AND transcribed = 1
            """,
            (project_id,),
        ).fetchall()

        generated_sub_blocks: list[dict] = []
        for mr in media_rows:
            cues_raw = json.loads(mr["cues_json"] or "[]")
            es_cues = [
                {
                    "time_ms": c.get("time_ms", 0),
                    "length_ms": c.get("length_ms", 3000),
                    "text": c.get("text_es") or c.get("text_en", ""),
                }
                for c in cues_raw
                if (c.get("text_es") or c.get("text_en", "")).strip()
            ]
            if not es_cues:
                continue
            stype_map = {
                "movie": "movie",
                "player_voice": "player",
                "custom_convo": "convo",
                "bark_bank": "bark",
            }
            generated_sub_blocks.append(
                {
                    "sound_id": mr["sound_id"],
                    "sub_type": stype_map.get(mr["asset_kind"], "convo"),
                    "descr": mr["speaker_hint"],
                    "cues": es_cues,
                }
            )

        if generated_sub_blocks:
            sub_bytes = generate_newdark_sub_bytes(generated_sub_blocks)
            for sub_dir in ["subtitles/spanish", "subtitles/english"] if overlay_active_paths else ["subtitles/spanish"]:
                out_sub = fm_dir / sub_dir / "fm_generated_es.sub"
                out_sub.parent.mkdir(parents=True, exist_ok=True)
                out_sub.write_bytes(sub_bytes)
                written_files.append(f"{sub_dir}/fm_generated_es.sub")

            # Ensure `enable_subtitles` in `fm.cfg` (backing up original `fm.cfg` first!)
            fm_cfg = fm_dir / "fm.cfg"
            fm_cfg_bak = fm_dir / BACKUP_DIR_NAME / "fm.cfg"
            if fm_cfg.exists() and not fm_cfg_bak.exists():
                fm_cfg_bak.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(fm_cfg, fm_cfg_bak)
            existing_cfg = fm_cfg.read_text(encoding="cp1252", errors="replace") if fm_cfg.exists() else ""
            if "enable_subtitles" not in existing_cfg.lower():
                sep = "\r\n" if existing_cfg and not existing_cfg.endswith("\n") else ""
                fm_cfg.write_text(f"{existing_cfg}{sep}enable_subtitles\r\n", encoding="cp1252")
                written_files.append("fm.cfg")

        pkg_fmt = (package_format or "none").lower()
        if pkg_fmt == "none" and build_zip_package:
            pkg_fmt = "zip"

        zip_out_path = ""
        if pkg_fmt in ("zip", "7z"):
            exports_dir = get_project_exports_dir(proj)
            exports_dir.mkdir(parents=True, exist_ok=True)
            clean_name = re.sub(r"\s*\(EN\)\s*", " ", fm_dir.name).strip()

            if is_base_game:
                # For base games, package ONLY the translated text patch files (lightweight ~200 KB patch!)
                patch_zip = exports_dir / f"{clean_name} - Parche Textos [ES-AR].zip"
                with zipfile.ZipFile(patch_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                    for rel in sorted(set(written_files)):
                        f = fm_dir / rel
                        if f.exists() and f.is_file():
                            zf.write(f, arcname=rel)
                zip_out_path = str(patch_zip)
            elif pkg_fmt == "7z":
                settings = get_settings(conn)
                seven_z, _ = get_tool_paths(settings.get("mxpack_path", r"C:\MXP.dev\MXPack-Thief"))
                if not seven_z:
                    raise RuntimeError("No se encontró 7z.exe en AngelLoader para comprimir en .7z.")
                out_7z = exports_dir / f"{clean_name} [ES-AR].7z"
                if out_7z.exists():
                    out_7z.unlink()
                subprocess.run(
                    [
                        str(seven_z),
                        "a",
                        "-t7z",
                        "-m0=lzma2",
                        "-mx=5",
                        "-ms=on",
                        f"-xr!{BACKUP_DIR_NAME}",
                        str(out_7z),
                        "*",
                    ],
                    cwd=str(fm_dir),
                    check=True,
                    capture_output=True,
                )
                zip_out_path = str(out_7z)
            else:
                zip_file = exports_dir / f"{clean_name} [ES-AR].zip"
                with zipfile.ZipFile(zip_file, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                    for f in fm_dir.rglob("*"):
                        if not f.is_file():
                            continue
                        rel = f.relative_to(fm_dir).as_posix()
                        if rel.startswith(BACKUP_DIR_NAME + "/"):
                            continue
                        zf.write(f, arcname=rel)
                zip_out_path = str(zip_file)

        return {
            "ok": True,
            "fm_path": str(fm_dir),
            "written_count": len(written_files),
            "written_files": written_files[:50],
            "zip_package_path": zip_out_path,
        }
    finally:
        conn.close()


def rollback_fm_to_english(project_id: int) -> dict[str, Any]:
    """Restore `_backup_original_en` (or `_backup_original_es` for base games) cleanly."""
    conn = get_conn()
    try:
        proj = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj:
            raise ValueError("Proyecto no encontrado.")
        fm_dir = pathlib.Path(proj["fm_path"])
        is_base_game = (proj["project_kind"] or "fm") == "base_game"
        bak_dir = fm_dir / (BASE_GAME_BACKUP_DIR_NAME if is_base_game else BACKUP_DIR_NAME)
        restored = 0
        if bak_dir.exists():
            for bf in bak_dir.rglob("*"):
                if bf.is_file():
                    rel = bf.relative_to(bak_dir)
                    dst = fm_dir / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(bf, dst)
                    restored += 1
            shutil.rmtree(bak_dir, ignore_errors=True)

        if not is_base_game:
            # Remove generated spanish directories & fm_generated_es.sub for FMs only
            for sp_dir in [
                fm_dir / "books" / "spanish",
                fm_dir / "strings" / "spanish",
                fm_dir / "subtitles" / "spanish",
            ]:
                if sp_dir.exists():
                    shutil.rmtree(sp_dir, ignore_errors=True)
            gen_en_sub = fm_dir / "subtitles" / "english" / "fm_generated_es.sub"
            if gen_en_sub.exists():
                gen_en_sub.unlink()
            if (fm_dir / "intrface").exists():
                for sp_i in (fm_dir / "intrface").glob("miss*/spanish"):
                    if sp_i.is_dir():
                        shutil.rmtree(sp_i, ignore_errors=True)

        return {"ok": True, "restored_files": restored}
    finally:
        conn.close()


# ==============================================================================
# FM Info / Description / Readme Notes (Not included in "Todo" segments)
# ==============================================================================


def _read_text_safe(path: pathlib.Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc).replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")


def list_fm_info_files(project_id: int) -> dict[str, Any]:
    """List root fm.ini and readme/notes text files for a Fan Mission project."""
    conn = get_conn()
    try:
        proj = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj:
            raise ValueError("Proyecto no encontrado.")
        if proj["project_kind"] == "base_game" or not proj["fm_path"]:
            return {"is_fm": False, "fm_dir": "", "files": []}
        fm_dir = pathlib.Path(proj["fm_path"])
        if not fm_dir.exists():
            return {"is_fm": True, "fm_dir": str(fm_dir), "files": []}

        candidates: list[pathlib.Path] = []
        fm_ini = fm_dir / "fm.ini"
        if fm_ini.is_file():
            candidates.append(fm_ini)

        skip_names = {"missflag.str", "cam_ext.cfg", "install.cfg", "user.cfg", "dark.cfg", "cam.cfg"}
        other_txt: list[pathlib.Path] = []
        for item in fm_dir.iterdir():
            if not item.is_file():
                continue
            low = item.name.lower()
            if low in skip_names or low == "fm.ini" or item.stem.lower().endswith("_es"):
                continue
            if item.suffix.lower() in (".txt", ".md", ".nfo"):
                other_txt.append(item)

        other_txt.sort(
            key=lambda p: (
                0 if any(k in p.stem.lower() for k in ("readme", "read_me", "info", "notes", "descr")) else 1,
                p.name.lower(),
            )
        )
        candidates.extend(other_txt)

        spanish_dir = fm_dir / "spanish"
        files_out: list[dict[str, Any]] = []
        for f in candidates:
            es_name = f"{f.stem}_ES{f.suffix}" if not f.stem.lower().endswith("_es") else f.name
            root_es = fm_dir / es_name
            legacy_sp = spanish_dir / f.name
            existing_es = root_es if root_es.is_file() else (legacy_sp if legacy_sp.is_file() else None)
            files_out.append(
                {
                    "rel_path": f.name,
                    "source_en": _read_text_safe(f),
                    "target_es": _read_text_safe(existing_es) if existing_es else "",
                    "saved_path": str(root_es),
                    "saved_rel_path": es_name,
                    "has_spanish": existing_es is not None,
                }
            )
        return {"is_fm": True, "fm_dir": str(fm_dir), "files": files_out}
    finally:
        conn.close()


def save_fm_info_file(project_id: int, rel_path: str, content_es: str) -> dict[str, Any]:
    """Save translated/edited FM description or readme notes as `<fm_dir>/<stem>_ES<suffix>` for AngelLoader."""
    clean_name = pathlib.Path(rel_path).name
    if not clean_name or clean_name != rel_path.strip():
        raise ValueError("Nombre de archivo inválido.")
    conn = get_conn()
    try:
        proj = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj or proj["project_kind"] == "base_game" or not proj["fm_path"]:
            raise ValueError("Solo disponible para Fan Missions.")
        fm_dir = pathlib.Path(proj["fm_path"])
        if not fm_dir.exists():
            raise ValueError("La carpeta de la FM no existe en disco.")
        p = pathlib.Path(clean_name)
        es_name = f"{p.stem}_ES{p.suffix}" if not p.stem.lower().endswith("_es") else clean_name
        dst = fm_dir / es_name
        crlf_text = content_es.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
        dst.write_bytes(crlf_text.encode("utf-8"))
        return {"ok": True, "saved_path": str(dst), "rel_path": clean_name, "saved_rel_path": es_name}
    finally:
        conn.close()
