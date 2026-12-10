"""
FastAPI REST & Media Streaming Server for Thief Lore & Translation Studio (T1 & T2).
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
from contextlib import asynccontextmanager
from typing import Any

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .angelloader_i18n import (
    download_repo_spanish_ini,
    get_angelloader_i18n_state,
    save_angelloader_spanish_ini,
    translate_angelloader_entries,
)
from .argento_reviewer import audit_project_argento
from .codec import validate_segment_gameplay
from .corpus import ensure_corpus_indexed, search_corpus
from .db import (
    BUNDLE_DIR,
    DATA_DIR,
    EXPORTS_DIR,
    MEDIA_CACHE_DIR,
    ROOT_DIR,
    get_conn,
    get_faction_registers,
    get_settings,
    get_style_guide_markdown,
    init_db,
    read_angelloader_paths,
    save_segment_variant,
    save_style_guide_markdown,
    update_settings,
    utc_now_iso,
)
from .fm_manager import (
    _scan_media_assets,
    discover_available_fms,
    discover_base_games,
    export_project_to_fm,
    get_project_exports_dir,
    get_project_summary,
    import_base_game,
    import_or_refresh_fm,
    list_fm_info_files,
    prepare_playable_media,
    propagate_template_group,
    rollback_fm_to_english,
    save_fm_info_file,
    validate_project_before_export,
)
from .gemini_service import (
    distill_corrections_into_style_guide,
    test_gemini_connection,
    translate_segments_cohesive,
    transcribe_and_translate_media,
)
from .local_dict import resolve_simple_segments_locally
from .local_models import (
    add_custom_language,
    delete_local_model,
    get_flores_catalog,
    get_models_catalog_state,
    remove_custom_language,
    start_model_download,
    translate_media_cues_active_engine,
    translate_segments_gguf,
    translate_segments_nllb,
    translate_text_snippet,
)
from .logger import ERROR_LOG_PATH, clear_error_log, log_error, read_error_log
from .mod_manager import (
    auto_sync_project_mod,
    export_project_as_mod,
    list_translation_mods,
    set_active_translation_mods,
)
from .replacements import (
    apply_replacement_rules,
    apply_rules_to_project,
    list_replacement_rules,
)
from .updater import check_for_updates, get_app_version, install_latest_update


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    ensure_corpus_indexed(force=False)
    # Pre-import example FM if empty, and backfill T1 base game goals/objects/titles if an older DB missed them
    try:
        conn = get_conn()
        proj_count = conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        t1_row = conn.execute("SELECT id FROM projects WHERE slug = 'base-game-t1'").fetchone()
        t1_needs_backfill = False
        if t1_row:
            goals_cnt = conn.execute(
                "SELECT COUNT(*) FROM segments WHERE project_id = ? AND category = 'goals'",
                (t1_row["id"],),
            ).fetchone()[0]
            t1_needs_backfill = goals_cnt == 0
        conn.close()
        if proj_count == 0:
            fms = discover_available_fms()
            for fm in fms:
                if "prophet" in fm["name"].lower():
                    import_or_refresh_fm(
                        fm_path_str=fm["path"],
                        archive_path_str=fm["archive_path"],
                        game=fm["game"],
                    )
                    break
        elif t1_needs_backfill:
            import_base_game("T1")
    except Exception:
        pass
    yield


app = FastAPI(
    title="ThiefTaffinTraductor (Keeper's Desk)",
    version=get_app_version(),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ==============================================================================
# Request Models
# ==============================================================================


class SettingsUpdateReq(BaseModel):
    mxpack_path: str | None = None
    angelloader_dir: str | None = None
    thief1_dir: str | None = None
    thief2_dir: str | None = None
    t1_fms_dir: str | None = None
    t2_fms_dir: str | None = None
    gemini_api_key: str | None = None
    gemini_model: str | None = None
    translation_engine: str | None = None
    local_model_id: str | None = None
    source_lang: str | None = None
    target_lang: str | None = None
    overlay_active_paths: str | None = None
    export_subfolder_name: str | None = None
    export_custom_path: str | None = None


class TestGeminiReq(BaseModel):
    api_key: str = ""
    model: str = ""


class AddLanguageReq(BaseModel):
    code: str


class SaveFmInfoReq(BaseModel):
    rel_path: str
    content_es: str


class TranslateSnippetReq(BaseModel):
    text: str


class SaveAngelLoaderI18nReq(BaseModel):
    entries: list[dict[str, Any]]
    target: str = "user"


class TranslateAngelLoaderReq(BaseModel):
    entries: list[dict[str, Any]]


class ImportFMReq(BaseModel):
    fm_path: str = ""
    archive_path: str = ""
    game: str = "T2"


class UpdateSegmentReq(BaseModel):
    target_es: str
    status: str = "approved"
    needs_review: bool = False
    review_flags: list[dict[str, Any]] | None = None
    translator_note: str | None = None
    register_hint: str | None = None
    record_learning: bool = True
    propagate_template: bool = True


class ToggleReviewReq(BaseModel):
    needs_review: bool
    flagged_term_en: str = ""
    flagged_term_es: str = ""
    reason: str = ""


class PropagateTermReq(BaseModel):
    find_es: str = ""
    replace_es: str
    term_en_for_glossary: str = ""
    save_to_glossary: bool = False


class TranslateReq(BaseModel):
    segment_ids: list[int] | None = None
    category: str = ""
    only_pending: bool = True
    max_segments: int = 60


class GlossaryUpsertReq(BaseModel):
    id: int | None = None
    term_en: str
    term_es: str
    category: str = "lore"
    status: str = "locked"
    alternatives: list[str] = Field(default_factory=list)
    notes: str = ""


class ReplacementUpsertReq(BaseModel):
    id: int | None = None
    find_text: str
    replace_text: str
    match_whole_word: bool = True
    case_sensitive: bool = False
    preserve_case: bool = True
    is_regex: bool = False
    scope_category: str = ""
    enabled: bool = True
    notes: str = ""


class StyleGuideSaveReq(BaseModel):
    markdown: str


class MediaCuesSaveReq(BaseModel):
    speaker_hint: str = ""
    cues: list[dict[str, Any]]
    status: str = "approved"


class MediaCuesTranslateReq(BaseModel):
    cues: list[dict[str, Any]] | None = None


class ExportReq(BaseModel):
    overlay_active_paths: bool = True
    build_zip_package: bool = False
    package_format: str = "none"  # none | 7z | zip


class ExportModReq(BaseModel):
    variant_name: str = "Argento"
    activate_now: bool = True


class ActivateModsReq(BaseModel):
    game: str = "T2"
    base_mod: str | None = None
    fm_mod: str | None = None
    default_mode: str | None = None


class OpenPathReq(BaseModel):
    path: str
    mode: str = "reveal"  # reveal | open


# ==============================================================================
# Settings & System Endpoints
# ==============================================================================


@app.get("/api/bootstrap")
def api_bootstrap():
    settings = get_settings()
    masked = dict(settings)
    raw_key = masked.get("gemini_api_key", "")
    masked["has_api_key"] = bool(raw_key.strip())
    masked["gemini_api_key_preview"] = (
        f"{raw_key[:6]}...{raw_key[-4:]}" if len(raw_key) >= 12 else ("Configurada" if raw_key else "")
    )
    masked.pop("gemini_api_key", None)

    conn = get_conn()
    try:
        projects = [
            get_project_summary(r["id"], conn=conn)
            for r in conn.execute("SELECT id FROM projects ORDER BY updated_at DESC").fetchall()
        ]
        corpus_cnt = conn.execute("SELECT COUNT(*) FROM corpus_entries").fetchone()[0]
        glossary_cnt = conn.execute("SELECT COUNT(*) FROM glossary_terms").fetchone()[0]
        memory_cnt = conn.execute("SELECT COUNT(*) FROM correction_memory").fetchone()[0]
    finally:
        conn.close()

    return {
        "settings": masked,
        "projects": projects,
        "registers": get_faction_registers(),
        "counts": {
            "corpus": corpus_cnt,
            "glossary": glossary_cnt,
            "memory": memory_cnt,
        },
    }


@app.post("/api/settings")
def api_update_settings(req: SettingsUpdateReq):
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    saved = update_settings(updates)
    raw_key = saved.get("gemini_api_key", "")
    return {
        "ok": True,
        "has_api_key": bool(raw_key.strip()),
        "gemini_model": saved.get("gemini_model", "gemini-2.5-flash"),
        "mxpack_path": saved.get("mxpack_path", ""),
    }


@app.post("/api/settings/test-gemini")
def api_test_gemini(req: TestGeminiReq):
    return test_gemini_connection(api_key_override=req.api_key, model_override=req.model)


@app.get("/api/models")
def api_list_models():
    return get_models_catalog_state()


@app.post("/api/models/{model_id}/download")
def api_download_model(model_id: str):
    try:
        return start_model_download(model_id)
    except Exception as exc:
        log_error("api_download_model", exc, {"model_id": model_id})
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/models/{model_id}")
def api_delete_model(model_id: str):
    try:
        return delete_local_model(model_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/languages/catalog")
def api_list_flores_catalog():
    return {"catalog": get_flores_catalog()}


@app.post("/api/languages/add")
def api_add_custom_language(req: AddLanguageReq):
    try:
        return {"languages": add_custom_language(req.code)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/languages/{code}")
def api_remove_custom_language(code: str):
    return {"languages": remove_custom_language(code)}


@app.get("/api/projects/{project_id}/fm-info")
def api_list_fm_info(project_id: int):
    try:
        return list_fm_info_files(project_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.put("/api/projects/{project_id}/fm-info")
def api_save_fm_info(project_id: int, req: SaveFmInfoReq):
    try:
        return save_fm_info_file(project_id, req.rel_path, req.content_es)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/{project_id}/fm-info/translate-selection")
def api_translate_fm_info_selection(project_id: int, req: TranslateSnippetReq):
    try:
        return translate_text_snippet(req.text)
    except Exception as exc:
        log_error("api_translate_fm_info_selection", exc, {"project_id": project_id})
        raise HTTPException(status_code=500, detail=str(exc)) from exc


# ==============================================================================
# AngelLoader UI Localization (`Spanish.ini`) Endpoints
# ==============================================================================


@app.get("/api/angelloader/i18n")
def api_get_angelloader_i18n():
    try:
        return get_angelloader_i18n_state()
    except Exception as exc:
        log_error("api_get_angelloader_i18n", exc)
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/angelloader/i18n/download-repo")
def api_download_angelloader_repo():
    try:
        return download_repo_spanish_ini()
    except Exception as exc:
        log_error("api_download_angelloader_repo", exc)
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.put("/api/angelloader/i18n/save")
def api_save_angelloader_i18n(req: SaveAngelLoaderI18nReq):
    try:
        return save_angelloader_spanish_ini(req.entries, target=req.target)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:
        log_error("api_save_angelloader_i18n", exc)
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/angelloader/i18n/translate-missing")
def api_translate_angelloader_missing(req: TranslateAngelLoaderReq):
    try:
        return translate_angelloader_entries(req.entries)
    except Exception as exc:
        log_error("api_translate_angelloader_missing", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


# ==============================================================================
# App Version & GitHub Self-Update Endpoints
# ==============================================================================


@app.get("/api/app/update-check")
def api_app_update_check():
    return check_for_updates()


@app.post("/api/app/update-install")
def api_app_update_install():
    try:
        return install_latest_update()
    except Exception as exc:
        log_error("api_app_update_install", exc)
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ==============================================================================
# Fan Missions & Projects Endpoints
# ==============================================================================


@app.get("/api/fms/discover")
def api_discover_fms():
    al = read_angelloader_paths(get_settings())
    return {
        "angelloader_found": bool(al.get("angelloader_dir")),
        "base_games": discover_base_games(),
        "fms": discover_available_fms(),
    }


@app.post("/api/projects/import-base-game")
def api_import_base_game(game: str = "T2"):
    try:
        proj = import_base_game(game=game)
        return {"ok": True, "project": proj}
    except Exception as exc:
        log_error("api_import_base_game", exc, {"game": game})
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/import")
def api_import_fm(req: ImportFMReq):
    try:
        proj = import_or_refresh_fm(
            fm_path_str=req.fm_path,
            archive_path_str=req.archive_path,
            game=req.game,
        )
        return {"ok": True, "project": proj}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/projects/{project_id}")
def api_get_project(project_id: int):
    try:
        return get_project_summary(project_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ==============================================================================
# Segments & "A VER" Agile Editing Endpoints
# ==============================================================================


@app.get("/api/projects/{project_id}/segments")
def api_list_segments(
    project_id: int,
    category: str = "",
    status: str = "",
    only_needs_review: bool = False,
    hide_inactive_titles: bool = True,
    hide_base_matches: bool = False,
    search: str = "",
    file_rel_path: str = "",
):
    conn = get_conn()
    try:
        sql = "SELECT * FROM segments WHERE project_id = ?"
        params: list[Any] = [project_id]

        if hide_inactive_titles:
            sql += " AND is_active_mission = 1"
        # Movie/video subtitles belong exclusively in "Diálogos & Videos", not the text editor
        sql += " AND NOT (category = 'subtitles' AND LOWER(entry_key) LIKE 'movie/%')"
        if hide_base_matches:
            sql += " AND status != 'base_match'"
        if category:
            sql += " AND category = ?"
            params.append(category)
        if status and status != "with_warnings":
            sql += " AND status = ?"
            params.append(status)
        if only_needs_review:
            sql += " AND needs_review = 1"
        if file_rel_path:
            sql += " AND file_rel_path = ?"
            params.append(file_rel_path)
        if search.strip():
            like = f"%{search.strip()}%"
            sql += " AND (source_en LIKE ? OR target_es LIKE ? OR entry_key LIKE ? OR file_rel_path LIKE ? OR review_flags_json LIKE ?)"
            params.extend([like, like, like, like, like])

        sql += """
            ORDER BY
                CASE category
                    WHEN 'titles' THEN 1
                    WHEN 'goals' THEN 2
                    WHEN 'books' THEN 3
                    WHEN 'objects' THEN 4
                    WHEN 'subtitles' THEN 5
                    ELSE 6
                END,
                file_rel_path,
                entry_index
        """
        rows = conn.execute(sql, params).fetchall()
        seg_ids = [r["id"] for r in rows]
        variants_by_seg: dict[int, list[dict[str, Any]]] = {}
        if seg_ids:
            placeholders = ",".join("?" for _ in seg_ids)
            v_rows = conn.execute(
                f"SELECT id, segment_id, model_label, target_es, created_at FROM segment_variants WHERE segment_id IN ({placeholders}) ORDER BY id ASC",
                seg_ids,
            ).fetchall()
            for vr in v_rows:
                variants_by_seg.setdefault(vr["segment_id"], []).append(dict(vr))

        items = []
        for r in rows:
            d = dict(r)
            d["review_flags"] = json.loads(d.pop("review_flags_json") or "[]")
            d["template_numbers"] = json.loads(d.pop("template_numbers_json") or "[]")
            d["variants"] = variants_by_seg.get(d["id"], [])
            d["issues"] = (
                validate_segment_gameplay(
                    source_en=d["source_en"],
                    target_es=d["target_es"],
                    category=d["category"],
                    key=d["entry_key"],
                )
                if d["target_es"].strip()
                else []
            )
            if status == "with_warnings" and not d["issues"]:
                continue
            items.append(d)
        return {"segments": items}
    finally:
        conn.close()


@app.put("/api/segments/{segment_id}")
def api_update_segment(segment_id: int, req: UpdateSegmentReq, background_tasks: BackgroundTasks):
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM segments WHERE id = ?", (segment_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Segmento no encontrado.")

        now = utc_now_iso()
        flags = (
            req.review_flags
            if req.review_flags is not None
            else json.loads(row["review_flags_json"] or "[]")
        )
        # If saving as approved without needs_review, mark flags as resolved
        if not req.needs_review and req.status == "approved":
            for f in flags:
                f["resolved"] = True

        flags_json = json.dumps(flags, ensure_ascii=False)
        nr_int = 1 if req.needs_review else 0
        final_status = "needs_review" if nr_int else req.status
        tuned_target_es = apply_replacement_rules(req.target_es, conn=conn, category=row["category"])

        conn.execute(
            """
            UPDATE segments
            SET target_es = ?,
                status = ?,
                needs_review = ?,
                review_flags_json = ?,
                translator_note = COALESCE(?, translator_note),
                register_hint = COALESCE(?, register_hint),
                updated_at = ?
            WHERE id = ?
            """,
            (
                tuned_target_es,
                final_status,
                nr_int,
                flags_json,
                req.translator_note,
                req.register_hint,
                now,
                segment_id,
            ),
        )

        # Record human edit into `correction_memory` when the user refines an AI/base draft!
        learned = False
        prev_ai = (row["ai_draft_es"] or row["target_es"] or "").strip()
        new_es = tuned_target_es.strip()
        if req.record_learning and new_es and prev_ai and new_es != prev_ai:
            conn.execute(
                """
                INSERT INTO correction_memory
                    (project_id, category, register, source_en, ai_draft_es, human_final_es, resolved_terms_json, note, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["project_id"],
                    row["category"],
                    req.register_hint or row["register_hint"],
                    row["source_en"],
                    prev_ai,
                    new_es,
                    flags_json,
                    req.translator_note or "",
                    now,
                ),
            )
            learned = True

        propagated = 0
        if req.propagate_template and row["template_group"]:
            propagated = propagate_template_group(
                conn=conn,
                project_id=row["project_id"],
                donor_segment_id=segment_id,
                template_group=row["template_group"],
                donor_target_es=tuned_target_es,
                donor_status=final_status,
                donor_needs_review=nr_int,
                donor_flags_json=flags_json,
            )

        if tuned_target_es.strip():
            save_segment_variant(
                conn,
                segment_id,
                "Manual",
                tuned_target_es,
                preserve_previous=row["target_es"],
            )

        conn.commit()
        background_tasks.add_task(auto_sync_project_mod, row["project_id"])
        updated = dict(conn.execute("SELECT * FROM segments WHERE id = ?", (segment_id,)).fetchone())
        updated["review_flags"] = json.loads(updated.pop("review_flags_json") or "[]")
        updated["template_numbers"] = json.loads(updated.pop("template_numbers_json") or "[]")
        updated["variants"] = [
            dict(vr)
            for vr in conn.execute(
                "SELECT id, segment_id, model_label, target_es, created_at FROM segment_variants WHERE segment_id = ? ORDER BY id ASC",
                (segment_id,),
            ).fetchall()
        ]
        updated["issues"] = validate_segment_gameplay(
            updated["source_en"], updated["target_es"], updated["category"], updated["entry_key"]
        )
        return {
            "ok": True,
            "segment": updated,
            "learned_correction": learned,
            "propagated_siblings": propagated,
        }
    finally:
        conn.close()


@app.post("/api/segments/{segment_id}/toggle-review")
def api_toggle_review(segment_id: int, req: ToggleReviewReq):
    """Quickly mark or unmark a segment (or specific term inside it) as 'A VER'."""
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM segments WHERE id = ?", (segment_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Segmento no encontrado.")
        flags = json.loads(row["review_flags_json"] or "[]")
        if req.needs_review and (req.flagged_term_en or req.flagged_term_es or req.reason):
            flags.append(
                {
                    "term_en": req.flagged_term_en or "Revisión manual",
                    "term_es": req.flagged_term_es or "",
                    "alternatives": [],
                    "reason": req.reason or "Marcado 'A VER' por el editor",
                    "resolved": False,
                }
            )
        nr_int = 1 if req.needs_review else 0
        if not req.needs_review:
            for f in flags:
                f["resolved"] = True
        new_status = "needs_review" if nr_int else ("approved" if row["target_es"].strip() else "pending")
        conn.execute(
            """
            UPDATE segments
            SET needs_review = ?, status = ?, review_flags_json = ?, updated_at = ?
            WHERE id = ?
            """,
            (nr_int, new_status, json.dumps(flags, ensure_ascii=False), utc_now_iso(), segment_id),
        )
        conn.commit()
        return {"ok": True, "needs_review": req.needs_review, "status": new_status, "review_flags": flags}
    finally:
        conn.close()


@app.post("/api/projects/{project_id}/propagate-term")
def api_propagate_term(project_id: int, req: PropagateTermReq):
    """Replace a term consistently across all translated segments of the mission & fix in Glossary."""
    find_es = req.find_es.strip()
    replace_es = req.replace_es.strip()
    term_en_clean = req.term_en_for_glossary.strip()
    if not replace_es:
        raise HTTPException(status_code=400, detail="Indicá el texto de reemplazo.")
    if not find_es and not term_en_clean:
        raise HTTPException(status_code=400, detail="Indicá el término en Idioma Original.")

    conn = get_conn()
    try:
        old_glossary_es = ""
        existing_glos = None
        if term_en_clean:
            existing_glos = conn.execute(
                "SELECT id, term_es FROM glossary_terms WHERE LOWER(term_en) = LOWER(?)",
                (term_en_clean,),
            ).fetchone()
            if existing_glos:
                old_glossary_es = (existing_glos["term_es"] or "").strip()

        rows = conn.execute(
            "SELECT id, source_en, target_es, status, needs_review, review_flags_json FROM segments WHERE project_id = ?",
            (project_id,),
        ).fetchall()

        en_pattern = re.compile(re.escape(term_en_clean), re.IGNORECASE) if term_en_clean else None
        now = utc_now_iso()
        replaced_count = 0
        flagged_count = 0
        matched_en_segments = 0

        for r in rows:
            src = r["source_en"] or ""
            tgt = r["target_es"] or ""
            has_src_term = bool(en_pattern and en_pattern.search(src))
            if has_src_term:
                matched_en_segments += 1

            flags = json.loads(r["review_flags_json"] or "[]")
            if not tgt.strip():
                continue

            # Candidate strings in target_es to replace with replace_es
            candidates: list[str] = []
            for cand in (find_es, old_glossary_es, term_en_clean):
                if cand and cand.lower() != replace_es.lower() and cand not in candidates:
                    candidates.append(cand)
            if term_en_clean:
                for fl in flags:
                    fl_en = (fl.get("term_en") or "").strip()
                    fl_es = (fl.get("term_es") or "").strip()
                    if fl_en.lower() == term_en_clean.lower() and fl_es and fl_es.lower() != replace_es.lower():
                        if fl_es not in candidates:
                            candidates.append(fl_es)

            new_txt = tgt
            for cand in candidates:
                pat = re.compile(re.escape(cand), re.IGNORECASE)
                if pat.search(new_txt):
                    new_txt = pat.sub(replace_es, new_txt)

            if new_txt != tgt:
                conn.execute(
                    "UPDATE segments SET target_es = ?, updated_at = ? WHERE id = ?",
                    (new_txt, now, r["id"]),
                )
                replaced_count += 1
            elif has_src_term and replace_es.lower() not in tgt.lower():
                # Original term exists in source, but AI used an unlisted phrasing: flag with Lore suggestion
                already = any(
                    (fl.get("term_en") or "").strip().lower() == term_en_clean.lower()
                    for fl in flags
                )
                if not already:
                    flags.append(
                        {
                            "term_en": term_en_clean,
                            "term_es": "",
                            "alternatives": [replace_es],
                            "reason": f"Glosario Lore: aplicá '{replace_es}'",
                            "resolved": False,
                        }
                    )
                    new_status = "needs_review" if r["status"] in ("ai_draft", "pending", "base_match") else r["status"]
                    conn.execute(
                        "UPDATE segments SET needs_review = 1, status = ?, review_flags_json = ?, updated_at = ? WHERE id = ?",
                        (new_status, json.dumps(flags, ensure_ascii=False), now, r["id"]),
                    )
                    flagged_count += 1

        if req.save_to_glossary and term_en_clean:
            if existing_glos:
                conn.execute(
                    "UPDATE glossary_terms SET term_es = ?, status = 'locked', updated_at = ? WHERE id = ?",
                    (replace_es, now, existing_glos["id"]),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO glossary_terms(term_en, term_es, category, status, alternatives_json, notes, updated_at)
                    VALUES (?, ?, 'lore', 'locked', ?, 'Fijado desde propagación global', ?)
                    """,
                    (
                        term_en_clean,
                        replace_es,
                        json.dumps([replace_es], ensure_ascii=False),
                        now,
                    ),
                )
        conn.commit()
        if replaced_count > 0:
            auto_sync_project_mod(project_id)
        return {
            "ok": True,
            "updated_segments": replaced_count,
            "flagged_segments": flagged_count,
            "matched_en_segments": matched_en_segments,
        }
    finally:
        conn.close()


# ==============================================================================
# Gemini Translation & Audio/Video Subtitling Endpoints
# ==============================================================================


@app.post("/api/projects/{project_id}/resolve-local")
def api_resolve_local(project_id: int, category: str = ""):
    try:
        res = resolve_simple_segments_locally(project_id=project_id, category=category, only_pending=True)
        auto_sync_project_mod(project_id)
        return {"ok": True, **res, "project": get_project_summary(project_id)}
    except Exception as exc:
        log_error("api_resolve_local", exc, {"project_id": project_id, "category": category})
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/{project_id}/audit-argento")
def api_audit_argento(project_id: int, category: str = ""):
    try:
        res = audit_project_argento(project_id=project_id, category=category)
        return {"ok": True, **res, "project": get_project_summary(project_id)}
    except Exception as exc:
        log_error("api_audit_argento", exc, {"project_id": project_id, "category": category})
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/{project_id}/translate")
def api_translate_project(project_id: int, req: TranslateReq):
    try:
        # Automatic zero-AI pre-pass for simple items/plaques when translating pending batches!
        local_resolved = 0
        if req.only_pending and not req.segment_ids:
            loc = resolve_simple_segments_locally(
                project_id=project_id, category=req.category, only_pending=True
            )
            local_resolved = loc["resolved_count"]

        settings = get_settings()
        engine = (settings.get("translation_engine") or "gemini").strip().lower()
        local_model_id = (settings.get("local_model_id") or "nllb-600m").strip()
        src_lang = (settings.get("source_lang") or "eng_Latn").strip()
        tgt_lang = (settings.get("target_lang") or "spa_Latn_AR").strip()

        if engine == "nllb":
            res = translate_segments_nllb(
                project_id=project_id,
                segment_ids=req.segment_ids,
                category=req.category,
                only_pending=req.only_pending,
                max_segments=req.max_segments,
                model_id=local_model_id,
                source_lang=src_lang,
                target_lang=tgt_lang,
            )
        elif engine == "gguf":
            res = translate_segments_gguf(
                project_id=project_id,
                segment_ids=req.segment_ids,
                category=req.category,
                only_pending=req.only_pending,
                max_segments=req.max_segments,
                model_id=local_model_id,
                source_lang=src_lang,
                target_lang=tgt_lang,
            )
        else:
            res = translate_segments_cohesive(
                project_id=project_id,
                segment_ids=req.segment_ids,
                category=req.category,
                only_pending=req.only_pending,
                max_segments=req.max_segments,
            )
        auto_sync_project_mod(project_id)
        return {
            "ok": True,
            "local_resolved": local_resolved,
            **res,
            "project": get_project_summary(project_id),
        }
    except Exception as exc:
        log_error("api_translate_project", exc, {"project_id": project_id, "req": req.model_dump()})
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/logs")
def api_get_logs():
    return {"log_path": str(ERROR_LOG_PATH), "content": read_error_log()}


@app.delete("/api/logs")
def api_clear_logs():
    clear_error_log()
    return {"ok": True}


@app.get("/api/projects/{project_id}/media")
def api_list_media(project_id: int, include_barks: bool = False):
    conn = get_conn()
    try:
        proj = conn.execute("SELECT id, fm_path FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj:
            raise HTTPException(status_code=404, detail="Proyecto no encontrado")

        total_existing = conn.execute(
            "SELECT COUNT(*) FROM media_assets WHERE project_id = ?", (project_id,)
        ).fetchone()[0]
        if total_existing == 0 and proj["fm_path"]:
            fm_dir = pathlib.Path(proj["fm_path"])
            if fm_dir.exists():
                _scan_media_assets(conn, project_id, fm_dir, utc_now_iso())
                conn.commit()

        sql = "SELECT * FROM media_assets WHERE project_id = ?"
        if not include_barks:
            sql += " AND asset_kind != 'bark_bank'"
        sql += " ORDER BY CASE asset_kind WHEN 'movie' THEN 1 WHEN 'player_voice' THEN 2 WHEN 'custom_convo' THEN 3 ELSE 4 END, rel_path"
        rows = conn.execute(sql, (project_id,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["cues"] = json.loads(d.pop("cues_json") or "[]")
            out.append(d)
        bark_total = conn.execute(
            "SELECT COUNT(*) FROM media_assets WHERE project_id = ? AND asset_kind = 'bark_bank'",
            (project_id,),
        ).fetchone()[0]
        return {"media": out, "bark_bank_count": bark_total}
    finally:
        conn.close()


@app.post("/api/projects/{project_id}/media/rescan")
def api_rescan_media(project_id: int):
    conn = get_conn()
    try:
        proj = conn.execute("SELECT id, fm_path FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj or not proj["fm_path"]:
            raise HTTPException(status_code=404, detail="Proyecto no encontrado")
        fm_dir = pathlib.Path(proj["fm_path"])
        if not fm_dir.exists():
            raise HTTPException(status_code=404, detail=f"No existe la carpeta: {fm_dir}")
        _scan_media_assets(conn, project_id, fm_dir, utc_now_iso())
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@app.get("/api/media-cache/stats")
def api_media_cache_stats():
    MEDIA_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    files = [p for p in MEDIA_CACHE_DIR.rglob("*") if p.is_file()]
    total_bytes = sum(p.stat().st_size for p in files)
    return {
        "file_count": len(files),
        "total_bytes": total_bytes,
        "cache_dir": str(MEDIA_CACHE_DIR),
    }


@app.delete("/api/media-cache")
def api_clear_media_cache():
    MEDIA_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    deleted = 0
    freed = 0
    for p in list(MEDIA_CACHE_DIR.rglob("*")):
        if p.is_file():
            sz = p.stat().st_size
            try:
                p.unlink()
                deleted += 1
                freed += sz
            except OSError:
                pass
    return {"ok": True, "deleted_files": deleted, "freed_bytes": freed}


@app.get("/api/projects/{project_id}/media/{media_id}/stream")
def api_stream_media(project_id: int, media_id: int):
    try:
        fpath, mime = prepare_playable_media(project_id, media_id)
        return FileResponse(path=str(fpath), media_type=mime, filename=fpath.name)
    except Exception as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/projects/{project_id}/media/{media_id}/transcribe")
def api_transcribe_media(project_id: int, media_id: int):
    try:
        asset = transcribe_and_translate_media(project_id, media_id)
        return {"ok": True, "media": asset}
    except Exception as exc:
        log_error("api_transcribe_media", exc, {"project_id": project_id, "media_id": media_id})
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/{project_id}/media/{media_id}/translate-cues")
def api_translate_media_cues(project_id: int, media_id: int, req: MediaCuesTranslateReq | None = None):
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM media_assets WHERE id = ? AND project_id = ?",
            (media_id, project_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Archivo multimedia no encontrado.")

        cues = req.cues if (req and req.cues is not None) else json.loads(row["cues_json"] or "[]")
        source_lines = [(c.get("text_en") or c.get("text_es") or "").strip() for c in cues]
        if not any(source_lines):
            raise HTTPException(status_code=400, detail="No hay líneas de subtítulo con texto para traducir.")

        translated_lines, model_used = translate_media_cues_active_engine(source_lines)
        updated_cues = []
        for idx, cue in enumerate(cues):
            c_copy = dict(cue)
            if not (c_copy.get("text_en") or "").strip() and source_lines[idx]:
                c_copy["text_en"] = source_lines[idx]
            if translated_lines[idx].strip():
                c_copy["text_es"] = translated_lines[idx].strip()
            updated_cues.append(c_copy)

        conn.execute(
            """
            UPDATE media_assets
            SET cues_json = ?,
                transcribed = 1,
                status = CASE WHEN status = 'approved' THEN 'approved' ELSE 'ai_draft' END,
                updated_at = ?
            WHERE id = ? AND project_id = ?
            """,
            (json.dumps(updated_cues, ensure_ascii=False), utc_now_iso(), media_id, project_id),
        )
        conn.commit()
        auto_sync_project_mod(project_id)
        return {"ok": True, "cues": updated_cues, "model_used": model_used}
    except HTTPException:
        raise
    except Exception as exc:
        log_error("api_translate_media_cues", exc, {"project_id": project_id, "media_id": media_id})
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.put("/api/projects/{project_id}/media/{media_id}")
def api_save_media_cues(project_id: int, media_id: int, req: MediaCuesSaveReq):
    conn = get_conn()
    try:
        conn.execute(
            """
            UPDATE media_assets
            SET speaker_hint = CASE WHEN ? != '' THEN ? ELSE speaker_hint END,
                cues_json = ?,
                transcribed = 1,
                status = ?,
                updated_at = ?
            WHERE id = ? AND project_id = ?
            """,
            (
                req.speaker_hint,
                req.speaker_hint,
                json.dumps(req.cues, ensure_ascii=False),
                req.status,
                utc_now_iso(),
                media_id,
                project_id,
            ),
        )
        conn.commit()
        auto_sync_project_mod(project_id)
        return {"ok": True}
    finally:
        conn.close()


# ==============================================================================
# Lore Glossary, Parallel Corpus & Style Learning Endpoints
# ==============================================================================


@app.get("/api/glossary")
def api_list_glossary(search: str = ""):
    conn = get_conn()
    try:
        if search.strip():
            like = f"%{search.strip()}%"
            rows = conn.execute(
                "SELECT * FROM glossary_terms WHERE term_en LIKE ? OR term_es LIKE ? OR notes LIKE ? ORDER BY term_en",
                (like, like, like),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM glossary_terms ORDER BY category, term_en").fetchall()
        items = []
        for r in rows:
            d = dict(r)
            d["alternatives"] = json.loads(d.pop("alternatives_json") or "[]")
            items.append(d)
        return {"terms": items}
    finally:
        conn.close()


@app.post("/api/glossary")
def api_upsert_glossary(req: GlossaryUpsertReq):
    conn = get_conn()
    try:
        now = utc_now_iso()
        ten = req.term_en.strip()
        tes = req.term_es.strip()
        alts_json = json.dumps(req.alternatives or [tes], ensure_ascii=False)

        # Look up previous Spanish translation so we can propagate the change across mission texts!
        prev_row = (
            conn.execute("SELECT id, term_es FROM glossary_terms WHERE id = ?", (req.id,)).fetchone()
            if req.id
            else conn.execute(
                "SELECT id, term_es FROM glossary_terms WHERE term_en = ? COLLATE NOCASE", (ten,)
            ).fetchone()
        )
        old_tes = (prev_row["term_es"] or "").strip() if prev_row else ""

        if req.id:
            conn.execute(
                """
                UPDATE glossary_terms
                SET term_en=?, term_es=?, category=?, status=?, alternatives_json=?, notes=?, updated_at=?
                WHERE id=?
                """,
                (ten, tes, req.category, req.status, alts_json, req.notes, now, req.id),
            )
        else:
            conn.execute(
                """
                INSERT INTO glossary_terms(term_en, term_es, category, status, alternatives_json, notes, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(term_en) DO UPDATE SET
                    term_es=excluded.term_es,
                    category=excluded.category,
                    status=excluded.status,
                    alternatives_json=excluded.alternatives_json,
                    notes=excluded.notes,
                    updated_at=excluded.updated_at
                """,
                (ten, tes, req.category, req.status, alts_json, req.notes, now),
            )

        # Propagate old_tes -> tes across all existing translated segments & subtitles immediately!
        updated_segments = 0
        if old_tes and tes and old_tes.lower() != tes.lower():
            lore_rule = [
                {
                    "find_text": old_tes,
                    "replace_text": tes,
                    "match_whole_word": 1,
                    "case_sensitive": 0,
                    "preserve_case": 1,
                    "enabled": 1,
                }
            ]
            seg_rows = conn.execute(
                "SELECT id, target_es, review_flags_json FROM segments WHERE target_es != ''"
            ).fetchall()
            for sr in seg_rows:
                new_es = apply_replacement_rules(sr["target_es"], rules=lore_rule)
                flags = json.loads(sr["review_flags_json"] or "[]")
                flags_changed = False
                for fl in flags:
                    if (fl.get("term_en") or "").strip().lower() == ten.lower():
                        fl["term_es"] = tes
                        flags_changed = True
                if new_es != sr["target_es"] or flags_changed:
                    conn.execute(
                        "UPDATE segments SET target_es = ?, review_flags_json = ?, updated_at = ? WHERE id = ?",
                        (new_es, json.dumps(flags, ensure_ascii=False), now, sr["id"]),
                    )
                    updated_segments += 1

            media_rows = conn.execute(
                "SELECT id, cues_json FROM media_assets WHERE transcribed = 1"
            ).fetchall()
            for mr in media_rows:
                cues = json.loads(mr["cues_json"] or "[]")
                m_changed = False
                for cue in cues:
                    old_c = cue.get("text_es", "")
                    if old_c:
                        new_c = apply_replacement_rules(old_c, rules=lore_rule)
                        if new_c != old_c:
                            cue["text_es"] = new_c
                            m_changed = True
                if m_changed:
                    conn.execute(
                        "UPDATE media_assets SET cues_json = ?, updated_at = ? WHERE id = ?",
                        (json.dumps(cues, ensure_ascii=False), now, mr["id"]),
                    )

        conn.commit()
        return {"ok": True, "updated_segments": updated_segments}
    except Exception as exc:
        log_error("api_upsert_glossary", exc, req.model_dump())
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@app.delete("/api/glossary/{term_id}")
def api_delete_glossary(term_id: int):
    conn = get_conn()
    try:
        conn.execute("DELETE FROM glossary_terms WHERE id = ?", (term_id,))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


# ==============================================================================
# Post-Translation Replacement Dictionary Endpoints
# ==============================================================================


@app.get("/api/replacements")
def api_list_replacements():
    return {"rules": list_replacement_rules(only_enabled=False)}


@app.post("/api/replacements")
def api_upsert_replacement(req: ReplacementUpsertReq):
    if not req.find_text.strip():
        raise HTTPException(status_code=400, detail="Indicá la palabra o frase a buscar.")
    conn = get_conn()
    try:
        now = utc_now_iso()
        if req.id:
            conn.execute(
                """
                UPDATE replacement_rules
                SET find_text=?, replace_text=?, match_whole_word=?, case_sensitive=?,
                    preserve_case=?, is_regex=?, scope_category=?, enabled=?, notes=?, updated_at=?
                WHERE id=?
                """,
                (
                    req.find_text.strip(),
                    req.replace_text,
                    1 if req.match_whole_word else 0,
                    1 if req.case_sensitive else 0,
                    1 if req.preserve_case else 0,
                    1 if req.is_regex else 0,
                    req.scope_category.strip(),
                    1 if req.enabled else 0,
                    req.notes,
                    now,
                    req.id,
                ),
            )
        else:
            conn.execute(
                """
                INSERT INTO replacement_rules
                    (find_text, replace_text, match_whole_word, case_sensitive, preserve_case, is_regex, scope_category, enabled, notes, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(find_text) DO UPDATE SET
                    replace_text=excluded.replace_text,
                    match_whole_word=excluded.match_whole_word,
                    case_sensitive=excluded.case_sensitive,
                    preserve_case=excluded.preserve_case,
                    is_regex=excluded.is_regex,
                    scope_category=excluded.scope_category,
                    enabled=excluded.enabled,
                    notes=excluded.notes,
                    updated_at=excluded.updated_at
                """,
                (
                    req.find_text.strip(),
                    req.replace_text,
                    1 if req.match_whole_word else 0,
                    1 if req.case_sensitive else 0,
                    1 if req.preserve_case else 0,
                    1 if req.is_regex else 0,
                    req.scope_category.strip(),
                    1 if req.enabled else 0,
                    req.notes,
                    now,
                ),
            )
        conn.commit()
        return {"ok": True, "rules": list_replacement_rules(conn=conn, only_enabled=False)}
    except Exception as exc:
        log_error("api_upsert_replacement", exc, req.model_dump())
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@app.delete("/api/replacements/{rule_id}")
def api_delete_replacement(rule_id: int):
    conn = get_conn()
    try:
        conn.execute("DELETE FROM replacement_rules WHERE id = ?", (rule_id,))
        conn.commit()
        return {"ok": True, "rules": list_replacement_rules(conn=conn, only_enabled=False)}
    finally:
        conn.close()


@app.post("/api/projects/{project_id}/apply-replacements")
def api_apply_replacements_to_project(project_id: int):
    try:
        res = apply_rules_to_project(project_id)
        auto_sync_project_mod(project_id)
        return {"ok": True, **res, "project": get_project_summary(project_id)}
    except Exception as exc:
        log_error("api_apply_replacements", exc, {"project_id": project_id})
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/corpus/search")
def api_search_corpus(
    q: str = Query(default=""),
    game: str = Query(default=""),
    category: str = Query(default=""),
    limit: int = Query(default=35, le=100),
):
    return {"results": search_corpus(q, game=game, category=category, limit=limit)}


@app.get("/api/style-memory")
def api_get_style_memory():
    conn = get_conn()
    try:
        corrs = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM correction_memory ORDER BY id DESC LIMIT 50"
            ).fetchall()
        ]
        return {
            "style_guide_markdown": get_style_guide_markdown(),
            "corrections": corrs,
        }
    finally:
        conn.close()


@app.put("/api/style-memory/guide")
def api_save_style_guide(req: StyleGuideSaveReq):
    saved = save_style_guide_markdown(req.markdown)
    return {"ok": True, "style_guide_markdown": saved}


@app.post("/api/style-memory/distill")
def api_distill_style():
    try:
        return distill_corrections_into_style_guide()
    except Exception as exc:
        log_error("api_distill_style", exc)
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ==============================================================================
# Validation, Export & Rollback Endpoints
# ==============================================================================


@app.get("/api/projects/{project_id}/validate")
def api_validate_export(project_id: int):
    return validate_project_before_export(project_id)


@app.post("/api/projects/{project_id}/export")
def api_export_project(project_id: int, req: ExportReq):
    try:
        res = export_project_to_fm(
            project_id=project_id,
            overlay_active_paths=req.overlay_active_paths,
            build_zip_package=req.build_zip_package,
            package_format=req.package_format,
        )
        return {**res, "project": get_project_summary(project_id)}
    except Exception as exc:
        log_error("api_export_project", exc, {"project_id": project_id})
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/{project_id}/export-mod")
def api_export_project_as_mod(project_id: int, req: ExportModReq):
    try:
        return export_project_as_mod(
            project_id=project_id,
            variant_name=req.variant_name,
            activate_now=req.activate_now,
        )
    except Exception as exc:
        log_error("api_export_project_as_mod", exc, {"project_id": project_id, **req.model_dump()})
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/mods")
def api_list_mods(game: str = "T2"):
    try:
        return list_translation_mods(game=game)
    except Exception as exc:
        log_error("api_list_mods", exc, {"game": game})
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/mods/activate")
def api_activate_mods(req: ActivateModsReq):
    try:
        return set_active_translation_mods(
            game=req.game,
            base_mod=req.base_mod,
            fm_mod=req.fm_mod,
            default_mode=req.default_mode,
        )
    except Exception as exc:
        log_error("api_activate_mods", exc, req.model_dump())
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/{project_id}/rollback")
def api_rollback_project(project_id: int):
    try:
        res = rollback_fm_to_english(project_id)
        return {**res, "project": get_project_summary(project_id)}
    except Exception as exc:
        log_error("api_rollback_project", exc, {"project_id": project_id})
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/projects/{project_id}/files")
def api_list_project_files(project_id: int):
    """List opened FM source files, exported ES files inside the FM, backup dir, and exported ZIPs if they exist on disk."""
    conn = get_conn()
    try:
        proj = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj:
            raise HTTPException(status_code=404, detail="Proyecto no encontrado.")
        fm_dir = pathlib.Path(proj["fm_path"])
        is_base_game = (proj["project_kind"] or "fm") == "base_game"
        bak_name = "_backup_original_es" if is_base_game else "_backup_original_en"
        bak_dir = fm_dir / bak_name
        exports_dir = get_project_exports_dir(proj)

        # 1. Key folders
        folders = [
            {
                "label": "Carpeta del Juego Original" if is_base_game else "Carpeta de la Misión (FM)",
                "path": str(fm_dir),
                "exists": fm_dir.exists(),
            },
            {
                "label": f"Respaldo Original ({bak_name})",
                "path": str(bak_dir),
                "exists": bak_dir.exists(),
            },
            {
                "label": f"Carpeta de Paquetes Exportados ({exports_dir.name})",
                "path": str(exports_dir),
                "exists": exports_dir.exists(),
            },
        ]

        # 2. Exported .7z / .zip packages in configured exports dir (and any legacy ones in data/exports)
        exported_zips: list[dict[str, Any]] = []
        seen_zips: set[str] = set()
        for z_root in (exports_dir, EXPORTS_DIR):
            if z_root.exists():
                arch_files = list(z_root.glob("*.7z")) + list(z_root.glob("*.zip"))
                for zf in sorted(arch_files, key=lambda x: x.stat().st_mtime, reverse=True):
                    zk = str(zf.resolve()).lower()
                    if zk in seen_zips:
                        continue
                    seen_zips.add(zk)
                    exported_zips.append(
                        {
                            "name": zf.name,
                            "path": str(zf),
                            "size_bytes": zf.stat().st_size,
                            "exists": True,
                        }
                    )

        # 3. Exported Spanish files inside the FM directory (books/spanish, strings/spanish, intrface/miss*/spanish, subtitles/spanish)
        exported_fm_files: list[dict[str, Any]] = []
        if fm_dir.exists():
            sp_candidates: list[pathlib.Path] = []
            for sub in ("books/spanish", "strings/spanish", "subtitles/spanish"):
                sp = fm_dir / sub
                if sp.exists():
                    sp_candidates.extend(sorted(p for p in sp.rglob("*") if p.is_file()))
            if (fm_dir / "intrface").exists():
                for sp_i in (fm_dir / "intrface").glob("miss*/spanish"):
                    if sp_i.is_dir():
                        sp_candidates.extend(sorted(p for p in sp_i.rglob("*") if p.is_file()))
            for p in sp_candidates:
                exported_fm_files.append(
                    {
                        "rel_path": p.relative_to(fm_dir).as_posix(),
                        "path": str(p),
                        "size_bytes": p.stat().st_size,
                        "exists": True,
                    }
                )

        # 4. Opened source files tracked by this project
        seg_files = conn.execute(
            "SELECT DISTINCT file_rel_path, category FROM segments WHERE project_id = ? ORDER BY category, file_rel_path",
            (project_id,),
        ).fetchall()
        opened_files: list[dict[str, Any]] = []
        for sf in seg_files:
            full = fm_dir / sf["file_rel_path"]
            opened_files.append(
                {
                    "category": sf["category"],
                    "rel_path": sf["file_rel_path"],
                    "path": str(full),
                    "exists": full.exists(),
                    "size_bytes": full.stat().st_size if full.exists() else 0,
                }
            )

        return {
            "folders": folders,
            "exported_zips": exported_zips,
            "exported_fm_files": exported_fm_files,
            "opened_files": opened_files,
        }
    finally:
        conn.close()


@app.post("/api/files/open")
def api_open_local_file(req: OpenPathReq):
    """Safely open or reveal a local project/exported file or folder in Windows Explorer."""
    target = pathlib.Path(req.path).resolve()
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"La ruta no existe en disco: {target}")

    # Allow only paths inside MXPack-Thief, data/, or registered project directories
    settings = get_settings()
    allowed_roots = [
        pathlib.Path(settings.get("mxpack_path", r"C:\MXP.dev\MXPack-Thief")).resolve(),
        DATA_DIR.resolve(),
    ]
    custom_exp = (settings.get("export_custom_path") or "").strip()
    if custom_exp:
        allowed_roots.append(pathlib.Path(custom_exp).resolve())
    conn = get_conn()
    try:
        for r in conn.execute("SELECT fm_path, archive_path FROM projects").fetchall():
            if r["fm_path"]:
                allowed_roots.append(pathlib.Path(r["fm_path"]).resolve())
                allowed_roots.append(get_project_exports_dir(r).resolve())
    finally:
        conn.close()

    if not any(target == root or root in target.parents for root in allowed_roots):
        raise HTTPException(status_code=403, detail="Ruta fuera de las carpetas permitidas del proyecto.")

    try:
        import platform

        sys_name = platform.system()
        if sys_name == "Windows":
            if target.is_dir():
                subprocess.Popen(["explorer", str(target)])
            elif req.mode == "open":
                os.startfile(str(target))
            else:
                subprocess.Popen(["explorer", f"/select,{target}"])
        elif sys_name == "Darwin":
            if req.mode == "reveal" and target.is_file():
                subprocess.Popen(["open", "-R", str(target)])
            else:
                subprocess.Popen(["open", str(target)])
        else:
            # Linux / BSD
            open_target = target.parent if (req.mode == "reveal" and target.is_file()) else target
            subprocess.Popen(["xdg-open", str(open_target)])
        return {"ok": True, "path": str(target)}
    except Exception as exc:
        log_error("api_open_local_file", exc, {"path": str(target), "mode": req.mode})
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# Serve built frontend static files when present (`frontend/dist`, supporting both source and PyInstaller bundle)
_FRONTEND_DIST = BUNDLE_DIR / "frontend" / "dist"
if not _FRONTEND_DIST.exists():
    _FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"
if _FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=str(_FRONTEND_DIST), html=True), name="frontend")
