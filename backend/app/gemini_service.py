"""
Gemini AI Cohesive Translation, Multimodal Dialogue Subtitler & Style Guide Distiller.

Features:
- Cohesive contextual batching (entire multi-page books & mission goal sets translated together
  so split sentences across `Page_0` -> `Page_1` flow naturally without overflowing pages).
- Lore RAG injection: Glossary + Faction Registers + Thief 1/2 Parallel Corpus + Living Argentine
  Style Guide + Recent Human Corrections (`correction_memory`).
- Template Group deduplication (translates 1 representative of randomized keypad notes and
  propagates exact numbers across all variants).
- Structured `"A VER"` (`needs_review` + `review_flags` with 2-3 Argentine/lore alternatives).
- Multimodal audio/movie transcription + Argentine Spanish subtitling (`snd/**` & `Movies/**`).
- Living Style Distiller: synthesizes human edits into permanent guidelines in `guia_estilo_argentina.md`.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from .corpus import search_corpus
from .db import (
    get_conn,
    get_faction_registers,
    get_settings,
    get_style_guide_markdown,
    save_segment_variant,
    save_style_guide_markdown,
    utc_now_iso,
)
from .fm_manager import extract_audio_for_gemini, propagate_template_group
from .replacements import apply_replacement_rules, list_replacement_rules


# ==============================================================================
# Structured Output Schemas for Gemini
# ==============================================================================


class ReviewFlagSchema(BaseModel):
    term_en: str = Field(description="Palabra, frase, nombre propio o giro original en inglés que conviene revisar.")
    term_es: str = Field(description="Traducción elegida e insertada actualmente en target_es.")
    alternatives: list[str] = Field(description="2 o 3 alternativas viables en español argentino / lore de Thief.")
    reason: str = Field(description="Breve explicación de por qué se marcó 'A VER' (neologismo, juego de palabras, calle/lugar, tono arcaico, pista de puzzle).")


class SegmentTranslationItem(BaseModel):
    segment_id: int = Field(description="ID numérico exacto del segmento recibido.")
    target_es: str = Field(
        description=(
            "Texto traducido limpio y listo para el juego (SIN escribir '[a ver]' dentro del texto; "
            "las dudas van en review_flags). Preservar saltos de línea y TODOS los números/códigos."
        )
    )
    needs_review: bool = Field(
        description="True si contiene neologismos, jerga inventada nueva, nombres propios dudosos, rimas/acertijos o giros que el editor humano debería confirmar ('A VER')."
    )
    register_used: str = Field(description="Registro aplicado (garrett, thief_street, hammerite_liturgical, mechanist_formal, pagan, noble_mage, ui_system).")
    translator_note: str = Field(description="Nota breve opcional sobre decisiones de tono, continuidad de página o lore.")
    review_flags: list[ReviewFlagSchema] = Field(default_factory=list)


class BatchTranslationResponse(BaseModel):
    translations: list[SegmentTranslationItem]


class MediaCueItem(BaseModel):
    time_ms: int = Field(description="Tiempo de inicio en milisegundos desde el comienzo del audio (ej. 0, 3400).")
    length_ms: int = Field(description="Duración en pantalla en milisegundos (mínimo 1200).")
    text_en: str = Field(description="Transcripción fiel en inglés de lo hablado en ese fragmento.")
    text_es: str = Field(description="Traducción cohesiva al español argentino respetando el lore de Thief y el hablante.")
    needs_review: bool = Field(description="True si hay audio confuso, jerga inventada o nombres propios dudosos ('A VER').")
    note: str = Field(description="Nota breve si hay duda auditiva o de lore.")


class MediaTranscriptionResponse(BaseModel):
    speaker_detected: str = Field(description="Quién habla (ej. 'Garrett', 'Padre Karras', 'Guardia Mecanista').")
    cues: list[MediaCueItem]


class StyleDistillResponse(BaseModel):
    summary_of_learnings: str = Field(description="Resumen claro de los patrones estilísticos y léxicos aprendidos de las ediciones humanas.")
    new_bullet_rules: list[str] = Field(description="Lista concisa de nuevas reglas concretas para agregar a la sección 5 de la Guía de Estilo.")
    suggested_glossary_additions: list[dict[str, str]] = Field(
        default_factory=list,
        description="Términos recurrentes [{term_en, term_es, notes}] detectados en las correcciones.",
    )


# ==============================================================================
# Helper: Client & Context Assembly
# ==============================================================================


def _get_client_and_model(conn=None) -> tuple[genai.Client, str]:
    settings = get_settings(conn)
    api_key = (settings.get("gemini_api_key") or "").strip()
    if not api_key:
        raise ValueError(
            "Falta configurar la API Key de Gemini. Abrí 'Configuración API' arriba a la derecha y pegá tu clave de Google AI Studio."
        )
    model = (settings.get("gemini_model") or "gemini-2.5-flash").strip()
    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(api_version="v1beta"),
    )
    return client, model


def _generate_with_retry(
    client: genai.Client,
    model: str,
    contents: Any,
    config: types.GenerateContentConfig,
) -> tuple[Any, str]:
    """
    Call Gemini `generate_content` with automatic backoff on transient 503/429 spikes
    and seamless fallback across active Gemini models if the primary model is overloaded.
    """
    raw_candidates = [model, "gemini-3.8-flash", "gemini-2.5-flash-lite", "gemini-flash-latest", "gemini-2.5-flash"]
    candidates: list[str] = []
    for c in raw_candidates:
        if c and c not in candidates:
            candidates.append(c)

    last_err: Exception | None = None
    for cand_model in candidates:
        for attempt in range(2):
            try:
                resp = client.models.generate_content(
                    model=cand_model,
                    contents=contents,
                    config=config,
                )
                return resp, cand_model
            except Exception as exc:
                last_err = exc
                msg = str(exc)
                if "404" in msg or "NOT_FOUND" in msg:
                    # Skip deprecated/unavailable model immediately and try next candidate
                    break
                is_transient = any(
                    k in msg for k in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "high demand")
                )
                if not is_transient:
                    raise
                if attempt == 0:
                    time.sleep(2.0)
                else:
                    break
    raise last_err if last_err else RuntimeError("Error desconocido al llamar a Gemini.")


def test_gemini_connection(api_key_override: str = "", model_override: str = "") -> dict[str, Any]:
    settings = get_settings()
    key = (api_key_override or settings.get("gemini_api_key") or "").strip()
    model = (model_override or settings.get("gemini_model") or "gemini-2.5-flash").strip()
    if not key:
        return {"ok": False, "error": "No se ingresó ninguna API Key."}
    try:
        client = genai.Client(
            api_key=key,
            http_options=types.HttpOptions(api_version="v1beta"),
        )
        resp = client.models.generate_content(
            model=model,
            contents="Respondé únicamente con la palabra: CONECTADO",
        )
        return {"ok": True, "model": model, "reply": (resp.text or "").strip()[:80]}
    except Exception as exc:
        return {"ok": False, "model": model, "error": str(exc)}


def _gather_lore_and_memory_context(conn, combined_en_text: str) -> str:
    """Build targeted Glossary + Correction Memory + Base Corpus snippet for the prompt."""
    # 1. Glossary terms (always include locked core + any matching term in text)
    g_rows = conn.execute(
        "SELECT term_en, term_es, status, alternatives_json, notes FROM glossary_terms ORDER BY id"
    ).fetchall()
    low_blob = combined_en_text.lower()
    matched_glossary: list[str] = []
    core_glossary: list[str] = []
    for r in g_rows:
        ten = r["term_en"]
        alts = ", ".join(json.loads(r["alternatives_json"] or "[]"))
        flag_tag = " [MARCAR 'A VER' SI APARECE]" if r["status"] == "review_default" else " [CANÓNICO]"
        line = f'- "{ten}" -> "{r["term_es"]}"{flag_tag} (Alternativas: {alts}). {r["notes"]}'
        if ten.lower() in low_blob:
            matched_glossary.append(line)
        elif len(core_glossary) < 18:
            core_glossary.append(line)

    # 2. Recent human corrections (Few-shot style memory!)
    corr_rows = conn.execute(
        """
        SELECT category, register, source_en, ai_draft_es, human_final_es, note
        FROM correction_memory
        ORDER BY id DESC LIMIT 12
        """
    ).fetchall()
    corr_lines: list[str] = []
    for cr in corr_rows:
        corr_lines.append(
            f'- [{cr["register"]}] EN: "{cr["source_en"][:140]}"\n'
            f'  Borrador previo: "{cr["ai_draft_es"][:140]}" -> Corrección preferida del usuario: "{cr["human_final_es"][:140]}"'
        )

    # 3. Search Base-Game Parallel Corpus for rare lore words in this batch
    rare_keywords = set(
        re.findall(
            r"\b(Karras|Cavador|Soulforge|Builder|Trickster|Hammerite|Mechanist|Pagan|Basso|Viktoria|Cetus|Karath|Burrick|Haunt|Sarnoth|Aetherial|Sheriff|Truart)\b",
            combined_en_text,
            re.IGNORECASE,
        )
    )
    corpus_examples: list[str] = []
    for kw in list(rare_keywords)[:4]:
        hits = search_corpus(kw, limit=2)
        for h in hits:
            if h.get("text_en") and h.get("text_es"):
                corpus_examples.append(
                    f'- [{h["game"]} {h["file_key"]}] EN: "{h["text_en"][:130]}" => ES original: "{h["text_es"][:130]}"'
                )

    sections: list[str] = ["### GLOSARIO DEL LORE ACTIVO"]
    sections.extend(matched_glossary + core_glossary[:12])
    if corr_lines:
        sections.append("\n### MEMORIA DE CORRECCIONES PREFERIDAS POR EL EDITOR (APRENDIZAJE ACTIVO)")
        sections.extend(corr_lines)
    if corpus_examples:
        sections.append("\n### REFERENCIAS DEL JUEGO BASE (THIEF 1 & 2 EN ESPAÑOL)")
        sections.extend(corpus_examples[:6])
    return "\n".join(sections)


# ==============================================================================
# Cohesive Batch Translation Engine
# ==============================================================================


def translate_segments_cohesive(
    project_id: int,
    segment_ids: list[int] | None = None,
    category: str = "",
    only_pending: bool = True,
    max_segments: int = 60,
) -> dict[str, Any]:
    """
    Translate a cohesive set of segments (grouped by file so multi-page books & mission goals
    keep full narrative continuity) using Gemini structured output.
    """
    conn = get_conn()
    try:
        client, model = _get_client_and_model(conn)
        proj = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj:
            raise ValueError("Proyecto no encontrado.")

        sql = """
            SELECT * FROM segments
            WHERE project_id = ? AND is_active_mission = 1
        """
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
        if not rows:
            return {"translated_count": 0, "propagated_templates": 0, "needs_review_count": 0}

        # Deduplicate template groups so we only translate ONE representative per template!
        seen_templates: set[str] = set()
        filtered_rows: list[dict] = []
        for r in rows:
            tg = r["template_group"]
            if tg:
                if tg in seen_templates:
                    continue
                seen_templates.add(tg)
            filtered_rows.append(r)

        # Group into cohesive batches (~14-16 segments per API call).
        # Keep multi-page books together, but chunk huge dictionary files (like OBJNAMES.STR or goals.str)
        # so Gemini structured JSON output never truncates!
        by_file: dict[str, list[dict]] = {}
        for r in filtered_rows:
            by_file.setdefault(r["file_rel_path"], []).append(r)

        MAX_BATCH_SEGS = 14
        MAX_BATCH_CHARS = 6500
        batches: list[list[dict]] = []
        cur_batch: list[dict] = []
        cur_chars = 0
        for _frel, fsegs in by_file.items():
            # Split single huge files (e.g. OBJNAMES.STR with 78 items, goals.str with 24 items)
            if len(fsegs) > MAX_BATCH_SEGS:
                if cur_batch:
                    batches.append(cur_batch)
                    cur_batch = []
                    cur_chars = 0
                for i in range(0, len(fsegs), MAX_BATCH_SEGS):
                    batches.append(fsegs[i : i + MAX_BATCH_SEGS])
                continue

            fchars = sum(len(s["source_en"]) for s in fsegs)
            if cur_batch and (len(cur_batch) + len(fsegs) > MAX_BATCH_SEGS or cur_chars + fchars > MAX_BATCH_CHARS):
                batches.append(cur_batch)
                cur_batch = []
                cur_chars = 0
            cur_batch.extend(fsegs)
            cur_chars += fchars
        if cur_batch:
            batches.append(cur_batch)

        style_guide = get_style_guide_markdown()
        registers = get_faction_registers()
        readme_ctx = (proj["readme_excerpt"] or "")[:1600]
        active_replacements = list_replacement_rules(conn=conn, only_enabled=True)

        total_translated = 0
        total_propagated = 0
        total_review = 0
        now = utc_now_iso()

        for batch in batches:
            combined_en = "\n".join(s["source_en"] for s in batch)
            lore_ctx = _gather_lore_and_memory_context(conn, combined_en)

            payload_items = []
            for s in batch:
                reg_key = s["register_hint"]
                reg_info = registers.get(reg_key, registers["garrett"])
                payload_items.append(
                    {
                        "segment_id": s["id"],
                        "category": s["category"],
                        "file": s["file_rel_path"],
                        "key": s["entry_key"],
                        "suggested_register": reg_key,
                        "register_guidance": reg_info["guidance"],
                        "source_en": s["source_en"],
                        **(
                            {"reference_es_previa": s["reference_es"]}
                            if (
                                (s.get("reference_es") or "").strip()
                                and (s.get("reference_es") or "").strip() != (s["source_en"] or "").strip()
                            )
                            else {}
                        ),
                    }
                )

            system_instruction = (
                "Sos un traductor literario y diseñador narrativo argentino experto en el universo de "
                "Thief: The Dark Project y Thief II: The Metal Age (motor Dark Engine / NewDark).\n\n"
                f"{style_guide}\n\n"
                f"{lore_ctx}\n\n"
                "REGLAS ESTRICTAS DE SALIDA:\n"
                "1. Devolvé exactamente un objeto por cada `segment_id` de entrada.\n"
                "2. Si un mismo archivo tiene `Page_0`, `Page_1`, etc., son páginas consecutivas del MISMO libro: "
                "si una oración se corta al final de `Page_0` y sigue en `Page_1`, mantené la continuidad gramatical perfecta "
                "entre ambas páginas y cuidá que cada página conserve una extensión similar al inglés para no desbordar el pergamino.\n"
                "3. JAMÁS cambies ni omitas códigos numéricos (ej. 15274, 2700, 5.000) porque rompen puzzles del juego.\n"
                "4. Si el segmento incluye `reference_es_previa` (una traducción española previa del juego original o de la FM), "
                "usala como referencia útil de lore y contexto, pero comparala siempre con `source_en` para corregir errores "
                "y adaptarla con naturalidad al español argentino/rioplatense según el registro de la facción.\n"
                "5. NO escribas literalmente '[a ver]' dentro de `target_es` (`target_es` debe quedar limpio y jugable); "
                "en cambio, poné `needs_review = true` y detallá cada término dudoso, neologismo, calle/taberna o juego de palabras "
                "en `review_flags` con 2-3 buenas alternativas para edición humana rápida.\n"
                "6. ADAPTACIÓN ARGENTINA/RIOPLATENSE OBLIGATORIA (salvo registro `hammerite_liturgical` con inglés arcaico):\n"
                "   - Si `source_en` YA está escrito en español neutro o de España (por ejemplo, textos base de ClanDLAN como "
                "'Por aquí! Tiene una espada!'), NO lo devuelvas copiado igual: reescribilo activamente al español argentino/rioplatense "
                "natural (ej. '¡Por acá! ¡Tiene una espada!').\n"
                "   - Reemplazá SIEMPRE los giros neutros o peninsulares por su equivalente rioplatense natural: "
                "`aquí` -> `acá`, `allí` -> `allá`/`ahí`, `tú` -> `vos`, `contigo` -> `con vos`, `a/de/para/por ti` -> `a/de/para/por vos`, "
                "verbos e imperativos de tuteo (`tienes`, `puedes`, `quieres`, `sabes`, `eres`, `encuentra`, `fíjate`, `llévate`, `date prisa`, `has visto`) "
                "-> voseo (`tenés`, `podés`, `querés`, `sabés`, `sos`, `encontrá`, `fijate`, `llevate`, `apurate`, `viste`), "
                "`vosotros` -> `ustedes`, `coger` -> `agarrar`/`tomar`, `coste` -> `costo`, `chaval` -> `pibe`/`muchacho`, `enfadado` -> `enojado`."
            )

            user_prompt = (
                f"MISIÓN: {proj['title']} ({proj['game']})\n"
                f"CONTEXTO DE LA MISIÓN (ReadMe):\n{readme_ctx}\n\n"
                f"SEGMENTOS A TRADUCIR DE FORMA COHESIVA:\n"
                f"{json.dumps(payload_items, ensure_ascii=False, indent=2)}"
            )

            resp, used_model = _generate_with_retry(
                client=client,
                model=model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    response_mime_type="application/json",
                    response_schema=BatchTranslationResponse,
                    temperature=0.25,
                    max_output_tokens=8192,
                ),
            )
            model = used_model

            raw_json = resp.text
            if not raw_json:
                raise RuntimeError("Gemini devolvió una respuesta vacía (posible límite de tokens o bloqueo de contenido).")
            parsed_resp = BatchTranslationResponse.model_validate_json(raw_json)
            seg_by_id = {s["id"]: s for s in batch}

            for item in parsed_resp.translations:
                orig_seg = seg_by_id.get(item.segment_id)
                if not orig_seg:
                    continue
                flags_list = [
                    {
                        "term_en": f.term_en,
                        "term_es": f.term_es,
                        "alternatives": f.alternatives,
                        "reason": f.reason,
                        "resolved": False,
                    }
                    for f in item.review_flags
                ]
                has_review = 1 if (item.needs_review or len(flags_list) > 0) else 0
                new_status = "needs_review" if has_review else "ai_draft"
                flags_json = json.dumps(flags_list, ensure_ascii=False)

                tuned_es = apply_replacement_rules(
                    item.target_es, rules=active_replacements, category=orig_seg["category"]
                )
                save_segment_variant(
                    conn,
                    item.segment_id,
                    f"gemini/{used_model}",
                    tuned_es,
                    preserve_previous=orig_seg["target_es"],
                )
                conn.execute(
                    """
                    UPDATE segments
                    SET ai_draft_es = ?,
                        target_es = ?,
                        status = ?,
                        needs_review = ?,
                        review_flags_json = ?,
                        register_hint = ?,
                        translator_note = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        tuned_es,
                        tuned_es,
                        new_status,
                        has_review,
                        flags_json,
                        item.register_used or orig_seg["register_hint"],
                        item.translator_note or "",
                        now,
                        item.segment_id,
                    ),
                )
                total_translated += 1
                if has_review:
                    total_review += 1

                # Propagate across template group siblings (e.g. 15274.str -> all 9 other vault notes!)
                if orig_seg["template_group"]:
                    prop = propagate_template_group(
                        conn=conn,
                        project_id=project_id,
                        donor_segment_id=item.segment_id,
                        template_group=orig_seg["template_group"],
                        donor_target_es=tuned_es,
                        donor_status=new_status,
                        donor_needs_review=has_review,
                        donor_flags_json=flags_json,
                    )
                    total_propagated += prop

            conn.commit()

        return {
            "translated_count": total_translated,
            "propagated_templates": total_propagated,
            "needs_review_count": total_review,
            "model_used": model,
        }
    finally:
        conn.close()


# ==============================================================================
# Multimodal Audio / Briefing Video Transcription & Translation
# ==============================================================================


def transcribe_and_translate_media(project_id: int, media_id: int) -> dict[str, Any]:
    """
    Use Gemini Multimodal (`Part.from_bytes`) to transcribe English voice/movie audio into
    timed cues (`time_ms`, `length_ms`, `text_en`) and translate cohesively to Argentine Spanish!
    """
    audio_path, mime_type = extract_audio_for_gemini(project_id, media_id)
    audio_bytes = audio_path.read_bytes()

    conn = get_conn()
    try:
        client, model = _get_client_and_model(conn)
        proj = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        asset = conn.execute(
            "SELECT * FROM media_assets WHERE id = ? AND project_id = ?", (media_id, project_id)
        ).fetchone()
        if not proj or not asset:
            raise ValueError("Recurso multimedia no encontrado.")

        style_guide = get_style_guide_markdown()
        lore_ctx = _gather_lore_and_memory_context(conn, proj["readme_excerpt"] or "")

        prompt = (
            f"Escuchá atentamente este archivo de audio/cinemática ('{asset['rel_path']}', hablante sugerido: '{asset['speaker_hint']}') "
            f"de la Fan Mission '{proj['title']}' de Thief.\n"
            f"Contexto de la misión:\n{(proj['readme_excerpt'] or '')[:1500]}\n\n"
            "TAREA:\n"
            "1. Transcribí fielmente en inglés todo diálogo o narración hablada (`text_en`), segmentado en subtítulos cómodos de leer "
            "(máximo ~2 líneas / 90 caracteres por subtítulo) con `time_ms` (milisegundos desde el inicio del audio) y `length_ms` (duración en ms).\n"
            "2. Traducí cada subtítulo al español argentino (`text_es`) siguiendo el lore de Thief y la voz del personaje "
            "(si habla Garrett, tono seco e irónico rioplatense; si es escritura/oración de Karras o Martillitas, tono litúrgico solemne).\n"
            "3. Si no hay voz hablada inteligible (solo efectos o música), devolvé `cues: []`.\n"
            "4. Marcá `needs_review = true` si algún término del lore, nombre propio o palabra poco clara en el audio requiere chequeo ('A VER')."
        )

        resp, _used_model = _generate_with_retry(
            client=client,
            model=model,
            contents=[
                types.Part.from_bytes(data=audio_bytes, mime_type=mime_type),
                prompt,
            ],
            config=types.GenerateContentConfig(
                system_instruction=f"{style_guide}\n\n{lore_ctx}",
                response_mime_type="application/json",
                response_schema=MediaTranscriptionResponse,
                temperature=0.2,
                max_output_tokens=8192,
            ),
        )

        parsed = MediaTranscriptionResponse.model_validate_json(resp.text)
        cues_list = [c.model_dump() for c in parsed.cues]
        has_review = any(c.get("needs_review") for c in cues_list)
        status = "needs_review" if has_review else ("approved" if not cues_list else "ai_draft")
        now = utc_now_iso()

        conn.execute(
            """
            UPDATE media_assets
            SET transcribed = 1,
                speaker_hint = CASE WHEN ? != '' THEN ? ELSE speaker_hint END,
                cues_json = ?,
                status = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                parsed.speaker_detected,
                parsed.speaker_detected,
                json.dumps(cues_list, ensure_ascii=False),
                status,
                now,
                media_id,
            ),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM media_assets WHERE id = ?", (media_id,)).fetchone()
        res = dict(updated)
        res["cues"] = cues_list
        return res
    finally:
        conn.close()


# ==============================================================================
# Living Style Guide Distiller (Learns from Manual Edits!)
# ==============================================================================


def distill_corrections_into_style_guide() -> dict[str, Any]:
    """
    Analyze recent human edits in `correction_memory` with Gemini and append concrete,
    reusable Argentine/Lore translation rules into `guia_estilo_argentina.md` + Glossary suggestions!
    """
    conn = get_conn()
    try:
        client, model = _get_client_and_model(conn)
        corrs = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM correction_memory ORDER BY id DESC LIMIT 40"
            ).fetchall()
        ]
        if not corrs:
            return {
                "ok": False,
                "message": "Todavía no hay correcciones manuales registradas para destilar aprendizaje.",
            }

        current_md = get_style_guide_markdown()
        prompt = (
            "Analizá estas correcciones manuales reales hechas por el traductor argentino sobre borradores previos de IA "
            "para Fan Missions de Thief 1 y 2:\n\n"
            f"{json.dumps(corrs, ensure_ascii=False, indent=2)}\n\n"
            "Guía de estilo actual:\n"
            f"{current_md}\n\n"
            "Extraé reglas concretas, concisas y accionables (preferencias de voseo, vocabulario rioplatense preferido vs rechazado, "
            "tratamiento de facciones, resoluciones de términos 'A VER') que NO estén ya repetidas en la guía actual, "
            "y sugerí términos puntuales para incorporar al Glosario si corresponde."
        )

        resp = client.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=StyleDistillResponse,
                temperature=0.2,
            ),
        )
        distilled = StyleDistillResponse.model_validate_json(resp.text)

        if distilled.new_bullet_rules:
            stamp = utc_now_iso()[:10]
            block = f"\n\n### Actualización aprendida ({stamp})\n" + "\n".join(
                f"- {rule}" for rule in distilled.new_bullet_rules
            )
            updated_md = current_md.rstrip() + block + "\n"
            save_style_guide_markdown(updated_md)
        else:
            updated_md = current_md

        # Optionally upsert suggested learned glossary terms if new
        now = utc_now_iso()
        added_terms = 0
        for g in distilled.suggested_glossary_additions:
            ten = (g.get("term_en") or "").strip()
            tes = (g.get("term_es") or "").strip()
            if ten and tes:
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO glossary_terms
                        (term_en, term_es, category, status, alternatives_json, notes, updated_at)
                    VALUES (?, ?, 'learned', 'learned', ?, ?, ?)
                    """,
                    (ten, tes, json.dumps([tes], ensure_ascii=False), g.get("notes", "Aprendido de ediciones manuales"), now),
                )
                if cur.rowcount > 0:
                    added_terms += 1
        conn.commit()

        return {
            "ok": True,
            "summary": distilled.summary_of_learnings,
            "new_rules": distilled.new_bullet_rules,
            "added_glossary_terms": added_terms,
            "style_guide_markdown": updated_md,
        }
    finally:
        conn.close()
