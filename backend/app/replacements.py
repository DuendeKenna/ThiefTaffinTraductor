"""
Post-Translation Replacement Dictionary & Special Pattern Engine (`replacement_rules`).

Supports both:
1. Simple word/phrase tuning rules (`is_regex = 0`, e.g. `coste -> costo`, `coger -> agarrar`)
2. Special contextual/regex pattern rules (`is_regex = 1`, optional `scope_category`, e.g.
   `Get X loot` / `Conseguí X de botín` -> `Lucrá X` ONLY in mission goals!)
"""

from __future__ import annotations

import json
import re
from typing import Any

from .db import get_conn, utc_now_iso

DEFAULT_REPLACEMENT_RULES: list[dict[str, Any]] = [
    {
        "find_text": r"(?:consegu[ií]|obten[eé]|rob[aá]|alcanz[aá]|junt[aá]|reun[ií]|llevate|hazte\s+con)\s+(?:al\s+menos\s+|un\s+m[ií]nimo\s+de\s+)?(\d[\d.,]*)\s+(?:monedas?\s+de\s+|de\s+|en\s+)?bot[ií]n",
        "replace_text": "Lucrá $1",
        "match_whole_word": 0,
        "case_sensitive": 0,
        "preserve_case": 1,
        "is_regex": 1,
        "scope_category": "goals",
        "enabled": 1,
        "notes": 'Regla especial ("Get X loot"): convierte objetivos de botín en "Lucrá X" sin afectar otros "conseguí".',
    },
    {
        "find_text": "coste",
        "replace_text": "costo",
        "match_whole_word": 1,
        "case_sensitive": 0,
        "preserve_case": 1,
        "is_regex": 0,
        "scope_category": "",
        "enabled": 1,
        "notes": "Adaptación rioplatense en descripciones de equipo (Coste -> Costo).",
    },
    {
        "find_text": "coger",
        "replace_text": "agarrar",
        "match_whole_word": 1,
        "case_sensitive": 0,
        "preserve_case": 1,
        "is_regex": 0,
        "scope_category": "",
        "enabled": 1,
        "notes": "Evitar uso peninsular involuntario.",
    },
    {
        "find_text": "vosotros",
        "replace_text": "ustedes",
        "match_whole_word": 1,
        "case_sensitive": 0,
        "preserve_case": 1,
        "is_regex": 0,
        "scope_category": "",
        "enabled": 0,
        "notes": "Desactivada por defecto para no pisar liturgia arcaica martillita; activar si querés forzar 'ustedes'.",
    },
]


def _apply_case_like(sample: str, replacement: str) -> str:
    if not sample or not replacement:
        return replacement
    if sample.isupper() and len(sample) > 1:
        return replacement.upper()
    if sample[0].isupper() and (len(sample) == 1 or sample[1:].islower() or not sample[1].isupper()):
        return replacement[0].upper() + replacement[1:]
    if sample[0].islower() and replacement[0].isupper():
        return replacement[0].lower() + replacement[1:]
    return replacement


def list_replacement_rules(conn=None, only_enabled: bool = False) -> list[dict[str, Any]]:
    own = conn is None
    c = conn or get_conn()
    try:
        sql = "SELECT * FROM replacement_rules"
        if only_enabled:
            sql += " WHERE enabled = 1"
        sql += " ORDER BY is_regex DESC, LENGTH(find_text) DESC, find_text COLLATE NOCASE"
        return [dict(r) for r in c.execute(sql).fetchall()]
    finally:
        if own:
            c.close()


def _expand_regex_replacement(match: re.Match, repl_template: str, preserve_case: bool) -> str:
    # Support both `$1` and `\1` backreferences cleanly
    py_template = re.sub(r"\$(\d+)", r"\\\1", repl_template)
    expanded = match.expand(py_template)
    if preserve_case:
        return _apply_case_like(match.group(0), expanded)
    return expanded


def apply_replacement_rules(
    text: str,
    rules: list[dict[str, Any]] | None = None,
    conn=None,
    category: str = "",
) -> str:
    """Apply all enabled replacement & special pattern rules matching `category` to `text`."""
    if not text:
        return text
    active_rules = rules if rules is not None else list_replacement_rules(conn=conn, only_enabled=True)
    if not active_rules:
        return text

    out = text
    for rule in active_rules:
        if not rule.get("enabled", 1):
            continue
        scope = (rule.get("scope_category") or "").strip().lower()
        if scope and category and scope != category.lower():
            continue

        find_t = (rule.get("find_text") or "").strip()
        repl_t = rule.get("replace_text") or ""
        if not find_t:
            continue

        flags = 0 if rule.get("case_sensitive", 0) else re.IGNORECASE
        preserve = bool(rule.get("preserve_case", 1) and not rule.get("case_sensitive", 0))

        try:
            if rule.get("is_regex", 0):
                out = re.sub(
                    find_t,
                    lambda m, rt=repl_t, pc=preserve: _expand_regex_replacement(m, rt, pc),
                    out,
                    flags=flags,
                )
            else:
                if find_t == repl_t:
                    continue
                escaped = re.escape(find_t)
                pattern_str = rf"(?<!\w){escaped}(?!\w)" if rule.get("match_whole_word", 1) else escaped
                if preserve:
                    out = re.sub(pattern_str, lambda m, r=repl_t: _apply_case_like(m.group(0), r), out, flags=flags)
                else:
                    out = re.sub(pattern_str, repl_t, out, flags=flags)
        except re.error:
            continue
    return out


def apply_rules_to_project(project_id: int) -> dict[str, Any]:
    """Run all active replacement & special rules across every translated segment & subtitle cue of a project."""
    conn = get_conn()
    try:
        rules = list_replacement_rules(conn=conn, only_enabled=True)
        if not rules:
            return {"updated_segments": 0, "updated_media": 0}

        now = utc_now_iso()
        seg_rows = conn.execute(
            "SELECT id, category, target_es FROM segments WHERE project_id = ? AND target_es != ''",
            (project_id,),
        ).fetchall()
        updated_segs = 0
        for r in seg_rows:
            new_es = apply_replacement_rules(r["target_es"], rules=rules, category=r["category"])
            if new_es != r["target_es"]:
                conn.execute(
                    "UPDATE segments SET target_es = ?, updated_at = ? WHERE id = ?",
                    (new_es, now, r["id"]),
                )
                updated_segs += 1

        media_rows = conn.execute(
            "SELECT id, cues_json FROM media_assets WHERE project_id = ? AND transcribed = 1",
            (project_id,),
        ).fetchall()
        updated_media = 0
        for m in media_rows:
            cues = json.loads(m["cues_json"] or "[]")
            changed = False
            for cue in cues:
                old_es = cue.get("text_es", "")
                if old_es:
                    new_es = apply_replacement_rules(old_es, rules=rules, category="subtitles")
                    if new_es != old_es:
                        cue["text_es"] = new_es
                        changed = True
            if changed:
                conn.execute(
                    "UPDATE media_assets SET cues_json = ?, updated_at = ? WHERE id = ?",
                    (json.dumps(cues, ensure_ascii=False), now, m["id"]),
                )
                updated_media += 1

        conn.commit()
        return {"updated_segments": updated_segs, "updated_media": updated_media}
    finally:
        conn.close()
