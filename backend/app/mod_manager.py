"""
Shared Translation Mod Manager (`cam_mod.ini` + `MODS\\Tradu_*` / `MODS\\TraduFM_*` + `tradu_prefs.json`).

Cross-compatible with BOTH:
- NewDark / AngelLoader (`uber_mod_path > FM dir > mod_path > resname_base`)
- `Config Thiefs.exe` (Thief_Configurator Rust + 98.css)
- Keeper's Desk (this app)
"""

from __future__ import annotations

import json
import pathlib
import re
import shutil
from typing import Any

from .codec import TargetKind
from .db import (
    DATA_DIR,
    ROOT_DIR,
    get_conn,
    get_settings,
    resolve_angelloader_dir,
    resolve_game_dir,
    utc_now_iso,
)
from .fm_manager import (
    _localized_spanish_rel_path,
    _read_base_game_ref_bytes,
    _read_original_bytes,
    _slugify,
)
from .parsers import (
    generate_newdark_sub_bytes,
    parse_str_bytes,
    parse_sub_bytes,
    rebuild_str_bytes,
    rebuild_sub_bytes,
)
from .replacements import apply_replacement_rules, list_replacement_rules

PREFS_FILENAME = "tradu_prefs.json"


def _game_dir(game: str) -> pathlib.Path:
    settings = get_settings()
    gdir = resolve_game_dir(game, settings)
    if gdir:
        return gdir
    return DATA_DIR / f"unconfigured_{game.lower()}"


def _prefs_path() -> pathlib.Path:
    """Store `tradu_prefs.json` in `ArgenTafferTweaks\\tradu_prefs.json` (fallback to T1/T2 or DATA_DIR)."""
    settings = get_settings()
    t1 = resolve_game_dir("T1", settings)
    t2 = resolve_game_dir("T2", settings)
    base_game = t1 if (t1 and t1.exists()) else (t2 if (t2 and t2.exists()) else None)
    if base_game:
        tweaks_dir = base_game.parent / "ArgenTafferTweaks"
        if tweaks_dir.exists() or (ROOT_DIR.parent.name.lower() == "argentaffertweaks"):
            tweaks_dir.mkdir(parents=True, exist_ok=True)
            return tweaks_dir / PREFS_FILENAME
        return base_game / PREFS_FILENAME
    if ROOT_DIR.parent.name.lower() == "argentaffertweaks":
        return ROOT_DIR.parent / PREFS_FILENAME
    return DATA_DIR / PREFS_FILENAME


def read_tradu_prefs() -> dict[str, Any]:
    p = _prefs_path()
    default = {
        "default_mode": "argento",
        "T1": {"base_mod": "", "fm_mod": ""},
        "T2": {"base_mod": "", "fm_mod": ""},
    }
    if not p.exists():
        return default
    try:
        data = json.loads(p.read_text(encoding="utf-8", errors="replace"))
        if isinstance(data, dict):
            default.update(data)
    except Exception:
        pass
    return default


def write_tradu_prefs(prefs: dict[str, Any]) -> None:
    p = _prefs_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(prefs, ensure_ascii=False, indent=2), encoding="utf-8")


def _parse_cam_mod_paths(cam_mod_path: pathlib.Path) -> tuple[list[str], list[str]]:
    """Return `(mod_path_entries, uber_mod_path_entries)` from active lines in `cam_mod.ini`."""
    if not cam_mod_path.exists():
        return [], []
    lines = cam_mod_path.read_text(encoding="cp1252", errors="replace").splitlines()
    mod_entries: list[str] = []
    uber_entries: list[str] = []
    for ln in lines:
        s = ln.strip()
        if not s or s.startswith(";"):
            continue
        if re.match(r"^mod_path\s+", s, re.IGNORECASE):
            val = re.sub(r"^mod_path\s+", "", s, flags=re.IGNORECASE).strip()
            mod_entries = [x.strip() for x in val.split("+") if x.strip()]
        elif re.match(r"^uber_mod_path\s+", s, re.IGNORECASE):
            val = re.sub(r"^uber_mod_path\s+", "", s, flags=re.IGNORECASE).strip()
            uber_entries = [x.strip() for x in val.split("+") if x.strip()]
    return mod_entries, uber_entries


def _is_tradu_base_entry(entry: str) -> bool:
    norm = entry.replace("/", "\\").lower().strip()
    return "\\mods\\tradu_" in f"\\{norm}" or norm.startswith("mods\\tradu_") or norm.startswith(".\\mods\\tradu_")


def _is_tradu_fm_entry(entry: str) -> bool:
    norm = entry.replace("/", "\\").lower().strip()
    return "\\mods\\tradufm_" in f"\\{norm}" or norm.startswith("mods\\tradufm_") or norm.startswith(".\\mods\\tradufm_")


def _extract_mod_folder_name(entry: str) -> str:
    return entry.replace("/", "\\").rstrip("\\").rsplit("\\", 1)[-1]


def list_translation_mods(game: str = "T2") -> dict[str, Any]:
    """Scan `MODS\\Tradu_*` and `MODS\\TraduFM_*` + read active state from `cam_mod.ini` & `tradu_prefs.json`."""
    g = "T1" if game.upper() == "T1" else "T2"
    gdir = _game_dir(g)
    mods_dir = gdir / "MODS"
    cam_mod_path = gdir / "cam_mod.ini"

    mod_entries, uber_entries = _parse_cam_mod_paths(cam_mod_path)
    active_base_mod = ""
    for e in mod_entries:
        if _is_tradu_base_entry(e):
            active_base_mod = _extract_mod_folder_name(e)
            break

    active_fm_mod = ""
    for e in uber_entries:
        if _is_tradu_fm_entry(e):
            active_fm_mod = _extract_mod_folder_name(e)
            break

    base_mods: list[dict[str, Any]] = []
    fm_mods: list[dict[str, Any]] = []
    if mods_dir.exists():
        for d in sorted(mods_dir.iterdir(), key=lambda x: x.name.lower()):
            if not d.is_dir():
                continue
            low = d.name.lower()
            if not (low.startswith("tradu_") or low.startswith("tradufm_")):
                continue
            meta_file = d / "tradu_mod.json"
            meta: dict[str, Any] = {}
            if meta_file.exists():
                try:
                    meta = json.loads(meta_file.read_text(encoding="utf-8", errors="replace"))
                except Exception:
                    pass
            kind = "fm" if low.startswith("tradufm_") else "base_game"
            info = {
                "id": d.name,
                "kind": kind,
                "label": meta.get("label") or d.name.replace("TraduFM_", "").replace("Tradu_", "").replace("_", " "),
                "variant": meta.get("variant") or "",
                "project_title": meta.get("project_title") or "",
                "updated_at": meta.get("updated_at") or "",
                "path": str(d),
                "active": (d.name.lower() == (active_fm_mod if kind == "fm" else active_base_mod).lower()),
            }
            if kind == "fm":
                fm_mods.append(info)
            else:
                base_mods.append(info)

    prefs = read_tradu_prefs()
    return {
        "game": g,
        "game_dir": str(gdir),
        "default_mode": prefs.get("default_mode", "argento"),
        "active_base_mod": active_base_mod,
        "active_fm_mod": active_fm_mod,
        "base_mods": base_mods,
        "fm_mods": fm_mods,
    }


def set_active_translation_mods(
    game: str = "T2",
    base_mod: str | None = None,
    fm_mod: str | None = None,
    default_mode: str | None = None,
) -> dict[str, Any]:
    """
    Safely update `cam_mod.ini` (`mod_path` for base game, `uber_mod_path` for active FM)
    and sync `tradu_prefs.json` so BOTH Keeper's Desk and Config Thiefs.exe stay in sync!
    """
    g = "T1" if game.upper() == "T1" else "T2"
    gdir = _game_dir(g)
    cam_mod_path = gdir / "cam_mod.ini"
    if not cam_mod_path.exists():
        raise FileNotFoundError(f"No se encontró cam_mod.ini en {gdir}")

    # One-time safety backup of cam_mod.ini
    bak = gdir / "cam_mod.ini.tradu_bak"
    if not bak.exists():
        shutil.copy2(cam_mod_path, bak)

    raw_text = cam_mod_path.read_text(encoding="cp1252", errors="replace")
    lines = raw_text.splitlines()
    mod_entries, uber_entries = _parse_cam_mod_paths(cam_mod_path)

    # Update mod_path (Base Game translation mod) if specified
    if base_mod is not None:
        cleaned_mod = [e for e in mod_entries if not _is_tradu_base_entry(e)]
        if base_mod.strip():
            cleaned_mod.insert(0, f".\\MODS\\{base_mod.strip()}")
        new_mod_line = f"mod_path {'+'.join(cleaned_mod)}" if cleaned_mod else ";mod_path"

        replaced = False
        for i, ln in enumerate(lines):
            if re.match(r"^\s*mod_path\s+", ln, re.IGNORECASE):
                lines[i] = new_mod_line
                replaced = True
                break
        if not replaced and cleaned_mod:
            lines.append(new_mod_line)

    # Update uber_mod_path (Active FM translation mod for AngelLoader) if specified
    if fm_mod is not None:
        cleaned_uber = [e for e in uber_entries if not _is_tradu_fm_entry(e)]
        if fm_mod.strip():
            cleaned_uber.insert(0, f".\\MODS\\{fm_mod.strip()}")
        new_uber_line = (
            f"uber_mod_path {'+'.join(cleaned_uber)}"
            if cleaned_uber
            else ";uber_mod_path"
        )

        replaced_u = False
        for i, ln in enumerate(lines):
            if re.match(r"^\s*uber_mod_path\s+", ln, re.IGNORECASE):
                lines[i] = new_uber_line
                replaced_u = True
                break
        if not replaced_u and cleaned_uber:
            # Insert right above mod_path if present, else append
            ins_idx = next(
                (i for i, ln in enumerate(lines) if re.match(r"^\s*mod_path\s+", ln, re.IGNORECASE)),
                len(lines),
            )
            lines.insert(ins_idx, new_uber_line)

    cam_mod_path.write_text("\r\n".join(lines) + "\r\n", encoding="cp1252")

    # Sync shared `tradu_prefs.json`
    prefs = read_tradu_prefs()
    if default_mode is not None and default_mode.strip():
        prefs["default_mode"] = default_mode.strip().lower()
    state = list_translation_mods(g)
    prefs[g] = {
        "base_mod": state["active_base_mod"],
        "fm_mod": state["active_fm_mod"],
    }
    write_tradu_prefs(prefs)
    return state


def export_project_as_mod(
    project_id: int,
    variant_name: str = "Argento",
    activate_now: bool = True,
) -> dict[str, Any]:
    """
    Export the active project (Base Game or Fan Mission) into a clean, non-destructive NewDark Mod folder:
    - Base game -> `MODS\\Tradu_<variant>\\` (activated in `mod_path`)
    - Fan Mission -> `MODS\\TraduFM_<slug>_<variant>\\` (activated in `uber_mod_path`)
    Never modifies any original game or FM file!
    """
    conn = get_conn()
    try:
        proj = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj:
            raise ValueError("Proyecto no encontrado.")

        game = "T1" if (proj["game"] or "T2").upper() == "T1" else "T2"
        is_base_game = (proj["project_kind"] or "fm") == "base_game"
        fm_dir = pathlib.Path(proj["fm_path"])
        gdir = _game_dir(game)

        clean_var = re.sub(r"[^A-Za-z0-9]+", "_", variant_name.strip()).strip("_") or "Argento"
        if is_base_game:
            mod_folder_name = f"Tradu_{clean_var}"
            label = f"Español {variant_name.strip()}"
        else:
            short_fm = re.sub(r"\s*\[.*?\]\s*|\s*\(.*?\)\s*", " ", proj["title"]).strip()
            fm_tok = re.sub(r"[^A-Za-z0-9]+", "", short_fm.title())[:24] or _slugify(proj["slug"])[:20]
            mod_folder_name = f"TraduFM_{fm_tok}_{clean_var}"
            label = f"{short_fm} ({variant_name.strip()})"

        mod_dir = gdir / "MODS" / mod_folder_name
        mod_dir.mkdir(parents=True, exist_ok=True)

        seg_rows = conn.execute(
            """
            SELECT category, file_rel_path, entry_index, entry_key, target_es
            FROM segments
            WHERE project_id = ? AND target_es != ''
            ORDER BY file_rel_path, entry_index
            """,
            (project_id,),
        ).fetchall()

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
        for rel_path, (cat, trans_map) in by_file.items():
            if cat == "scripts":
                continue
            orig_bytes = (
                _read_base_game_ref_bytes(fm_dir, rel_path)
                if is_base_game
                else _read_original_bytes(fm_dir, rel_path)
            )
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
                targets = [rel_path]
            elif game == "T2":
                # T2 uses `language spanish+english`: write `spanish/` + root/english mirror for 100% override
                sp_rel = _localized_spanish_rel_path(rel_path)
                targets = list(dict.fromkeys([sp_rel, rel_path]))
            else:
                # T1 uses `language english` in install.cfg: write original path + `spanish/`
                sp_rel = _localized_spanish_rel_path(rel_path)
                targets = list(dict.fromkeys([rel_path, sp_rel]))

            for t_rel in targets:
                out_p = mod_dir / t_rel
                out_p.parent.mkdir(parents=True, exist_ok=True)
                out_p.write_bytes(compiled_bytes)
                written_files.append(t_rel)

            # Copy goal background art (`page000.png`/`.pcx`) into mod's intrface/miss*/spanish if present
            if cat == "goals" and not is_base_game:
                orig_parent = (fm_dir / rel_path).parent
                if orig_parent.exists():
                    sp_goal_dir = (mod_dir / _localized_spanish_rel_path(rel_path)).parent
                    for art in orig_parent.iterdir():
                        if art.is_file() and art.suffix.lower() in (".png", ".pcx", ".tga", ".cel"):
                            dst_art = sp_goal_dir / art.name
                            if not dst_art.exists():
                                sp_goal_dir.mkdir(parents=True, exist_ok=True)
                                shutil.copy2(art, dst_art)

        # Also compile AI-generated audio/movie subtitles into the mod!
        media_rows = conn.execute(
            "SELECT asset_kind, sound_id, speaker_hint, cues_json FROM media_assets WHERE project_id = ? AND transcribed = 1",
            (project_id,),
        ).fetchall()
        gen_blocks = []
        for mr in media_rows:
            cues_raw = json.loads(mr["cues_json"] or "[]")
            es_cues = [
                {
                    "time_ms": c.get("time_ms", 0),
                    "length_ms": c.get("length_ms", 3000),
                    "text": apply_replacement_rules(
                        c.get("text_es") or c.get("text_en", ""), rules=active_replacements, category="subtitles"
                    ),
                }
                for c in cues_raw
                if (c.get("text_es") or c.get("text_en", "")).strip()
            ]
            if es_cues:
                stype_map = {"movie": "movie", "player_voice": "player", "custom_convo": "convo", "bark_bank": "bark"}
                gen_blocks.append(
                    {
                        "sound_id": mr["sound_id"],
                        "sub_type": stype_map.get(mr["asset_kind"], "convo"),
                        "descr": mr["speaker_hint"],
                        "cues": es_cues,
                    }
                )
        if gen_blocks:
            sub_bytes = generate_newdark_sub_bytes(gen_blocks)
            for sdir in ("subtitles/spanish", "subtitles/english"):
                sp = mod_dir / sdir / f"{mod_folder_name}.sub"
                sp.parent.mkdir(parents=True, exist_ok=True)
                sp.write_bytes(sub_bytes)
                written_files.append(f"{sdir}/{mod_folder_name}.sub")

        # Write `tradu_mod.json` metadata (read by both Keeper's Desk & Config Thiefs.exe!)
        meta = {
            "id": mod_folder_name,
            "kind": "base_game" if is_base_game else "fm",
            "game": game,
            "variant": clean_var.lower(),
            "label": label,
            "project_title": proj["title"],
            "file_count": len(written_files),
            "updated_at": utc_now_iso(),
        }
        (mod_dir / "tradu_mod.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

        mod_state = None
        if activate_now:
            if is_base_game:
                mod_state = set_active_translation_mods(game=game, base_mod=mod_folder_name)
            else:
                mod_state = set_active_translation_mods(game=game, fm_mod=mod_folder_name)
        else:
            mod_state = list_translation_mods(game)

        return {
            "ok": True,
            "mod_id": mod_folder_name,
            "mod_path": str(mod_dir),
            "written_count": len(written_files),
            "activated": activate_now,
            "mods_state": mod_state,
        }
    finally:
        conn.close()


def sync_angelloader_fm_spanish(fm_dir: pathlib.Path, game: str) -> bool:
    """
    Update AngelLoader's `Data/FMData.ini` for an installed FM so `spanish` is listed
    in `Langs=` (e.g. `Langs=english,spanish`) and `SelectedLang=spanish` is enabled
    automatically (without overwriting a user's explicit non-default choice).
    """
    al_dir = resolve_angelloader_dir(get_settings())
    if not al_dir:
        return False
    fmdata_path = al_dir / "Data" / "FMData.ini"
    if not fmdata_path.is_file():
        return False

    target_dir_low = fm_dir.name.lower()
    target_game_low = "thief1" if game.upper() == "T1" else "thief2"

    raw = fmdata_path.read_bytes().decode("utf-8", errors="replace")
    lines = raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")

    # Split into header + [FM] blocks
    blocks: list[list[str]] = []
    cur: list[str] = []
    for ln in lines:
        if ln.strip() == "[FM]":
            blocks.append(cur)
            cur = [ln]
        else:
            cur.append(ln)
    blocks.append(cur)

    changed = False
    for b_idx, blk in enumerate(blocks):
        if not blk or blk[0].strip() != "[FM]":
            continue
        kv: dict[str, str] = {}
        for ln in blk[1:]:
            if "=" in ln:
                k, v = ln.split("=", 1)
                kv[k.strip()] = v.strip()
        if kv.get("InstalledDir", "").lower() != target_dir_low:
            continue
        if kv.get("Game", "").lower() != target_game_low:
            continue

        # Ensure LangsScanned=True, spanish in Langs=, and SelectedLang=spanish if unset
        has_langs = False
        has_langs_scanned = False
        has_selected_lang = False
        new_blk: list[str] = []
        langs_insert_pos = -1

        for ln in blk:
            s = ln.strip()
            if s.startswith("LangsScanned="):
                has_langs_scanned = True
                if s != "LangsScanned=True":
                    changed = True
                new_blk.append("LangsScanned=True")
            elif s.startswith("Langs="):
                has_langs = True
                existing_langs = [x.strip().lower() for x in s[6:].split(",") if x.strip()]
                if "spanish" not in existing_langs:
                    existing_langs.append("spanish")
                    changed = True
                new_blk.append("Langs=" + ",".join(existing_langs))
                langs_insert_pos = len(new_blk)
            elif s.startswith("SelectedLang="):
                has_selected_lang = True
                val = s[13:].strip().lower()
                if not val or val == "default":
                    new_blk.append("SelectedLang=spanish")
                    changed = True
                else:
                    new_blk.append(ln)
            else:
                new_blk.append(ln)

        if not has_langs_scanned:
            new_blk.append("LangsScanned=True")
            changed = True
        if not has_langs:
            new_blk.append("Langs=english,spanish")
            langs_insert_pos = len(new_blk)
            changed = True
        if not has_selected_lang:
            if langs_insert_pos != -1:
                new_blk.insert(langs_insert_pos, "SelectedLang=spanish")
            else:
                new_blk.append("SelectedLang=spanish")
            changed = True

        blocks[b_idx] = new_blk
        break

    if changed:
        out_lines: list[str] = []
        for blk in blocks:
            out_lines.extend(blk)
        out_text = "\r\n".join(out_lines)
        tmp_path = fmdata_path.with_name("FMData.ini.ttt_tmp")
        tmp_path.write_bytes(out_text.encode("utf-8"))
        tmp_path.replace(fmdata_path)
    return changed


def auto_sync_project_mod(project_id: int) -> dict[str, Any] | None:
    """
    Automatically keep translations synced non-destructively whenever edits or
    translations are saved:
    - Base games (`T1` / `T2`) -> `MODS\\Tradu_Propia\\` (never touches ClanDLAN files)
    - Fan Missions (`fm`) -> `spanish/` subfolders inside the FM directory itself
      (never overwrites original English files, ready to zip/distribute via AngelLoader!)
    """
    conn = get_conn()
    try:
        proj = conn.execute(
            "SELECT id, project_kind, game, fm_path FROM projects WHERE id = ?",
            (project_id,),
        ).fetchone()
        if not proj:
            return None
        has_work = (
            conn.execute(
                "SELECT 1 FROM segments WHERE project_id = ? AND target_es != '' LIMIT 1",
                (project_id,),
            ).fetchone()
            or conn.execute(
                "SELECT 1 FROM media_assets WHERE project_id = ? AND transcribed = 1 LIMIT 1",
                (project_id,),
            ).fetchone()
        )
        if not has_work:
            return None
        is_base_game = (proj["project_kind"] or "fm") == "base_game"
        fm_path_str = proj["fm_path"] or ""
        game_code = proj["game"] or "T2"
    finally:
        conn.close()

    try:
        if is_base_game:
            return export_project_as_mod(project_id=project_id, variant_name="Propia", activate_now=False)
        from .fm_manager import export_project_to_fm

        res = export_project_to_fm(
            project_id=project_id,
            overlay_active_paths=False,
            build_zip_package=False,
            package_format="none",
        )
        if fm_path_str:
            sync_angelloader_fm_spanish(pathlib.Path(fm_path_str), game_code)
        return res
    except Exception:
        return None
