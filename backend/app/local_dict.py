"""
Local Fast Dictionary & Compositional Pattern Engine (Zero-AI) for Thief 1 & Thief 2.

Resolves simple inventory items, keys, arrows, bombs, potions, plaques, camera panels,
proper names, exact Glossary matches, and exact Base-Game Corpus matches in milliseconds
without spending Gemini API tokens or risking 503 latency!
"""

from __future__ import annotations

import json
import re
from typing import Any

from .db import get_conn, utc_now_iso
from .fm_manager import propagate_template_group

# Curated Thief 1/2/FM Argentine-friendly simple item & plaque dictionary (lowercase keys)
SIMPLE_ITEM_DICT: dict[str, str] = {
    # Basic objects, tools & weapons
    "a key": "Una llave",
    "key": "Llave",
    "keys": "Llaves",
    "a book": "Un libro",
    "book": "Libro",
    "a lantern": "Un farol",
    "lantern": "Farol",
    "stool": "Taburete",
    "mug": "Jarra",
    "ale": "Cerveza",
    "wine": "Vino",
    "bread": "Pan",
    "cheese": "Queso",
    "apple": "Manzana",
    "axe": "Hacha",
    "spear": "Lanza",
    "dagger": "Daga",
    "sword": "Espada",
    "tongs": "Tenazas",
    "rosary": "Rosario",
    "teapot": "Tetera",
    "inkwell": "Tintero",
    "caltrop": "Abrojo",
    "caltrops": "Abrojos",
    "clothes": "Ropa",
    "crowbar": "Barreta",
    "bare hands": "Manos desnudas",
    "instructions": "Instrucciones",
    "a hot tip": "Un buen dato",
    "hot tip": "Buen dato",
    "word on the street": "Rumores callejeros",
    "a threatening note": "Una nota amenazante",
    "torch snuffer": "Apagavelas",
    "grappling hook": "Gancho de agarre",
    "throwing knife": "Cuchillo arrojadizo",
    "throwing dart": "Dardo arrojadizo",
    "ir grenade": "Granada infrarroja",
    "mysterious potion": "Poción misteriosa",
    "peculiar bracelet": "Brazalete peculiar",
    "intruder painting": "Cuadro del intruso",
    "entangling vines": "Enredaderas atrapantes",
    "hand of karras": "Mano de Karras",
    "gem of sarnoth": "Gema de Sarnoth",
    "cavador's gas mask": "Máscara antigás de Cavador",
    "novices' instructions": "Instrucciones para novicios",
    "elemental cage (empty)": "Jaula elemental (vacía)",
    "caged water elemental": "Elemental de agua enjaulado",
    "bottle of poisoned wine": "Botella de vino envenenado",
    "crate of poisoned wine bottles": "Cajón de botellas de vino envenenado",
    "final-stage growth procedures": "Procedimientos de etapa final de cultivo",
    "on the use of elemental spirits in alchemy": "Sobre el uso de espíritus elementales en la alquimia",
    # Plaques, labels & switches
    "alarm control": "Control de alarma",
    "power control": "Control de energía",
    "camera control": "Control de cámaras",
    "security control": "Control de seguridad",
    "door control": "Control de puerta",
    "gate control": "Control de portón",
    "elevator control": "Control del ascensor",
    "lock": "Cerradura",
    "unlock": "Destrabar",
    "open": "Abrir",
    "close": "Cerrar",
    "on": "Encendido",
    "off": "Apagado",
    "warning": "Advertencia",
    "danger": "Peligro",
    "keep out": "Prohibido el paso",
    "no entry": "Prohibida la entrada",
    "exit": "Salida",
    "entrance": "Entrada",
    "storage": "Depósito",
    "armory": "Armería",
    "kitchen": "Cocina",
    "library": "Biblioteca",
    "office": "Oficina",
    "basement": "Sótano",
    "cellar": "Bodega",
    "chapel": "Capilla",
    "crypt": "Cripta",
    "sewers": "Cloacas",
    "laboratory": "Laboratorio",
    "barracks": "Barracas",
    "guardhouse": "Puesto de guardia",
    "infirmary": "Enfermería",
    "treasury": "Tesorería",
    "vault": "Bóveda",
    "courtyard": "Patio",
    "garden": "Jardín",
    "workshop": "Taller",
}

# Compositional fragments for "<X> Key", "<X> Arrow", "<X> Bomb", "Potion of <X>"
KEY_PLACE_MAP: dict[str, str] = {
    "cells": "de las celdas",
    "cell": "de la celda",
    "crypt": "de la cripta",
    "armory": "de la armería",
    "mansion": "de la mansión",
    "elevator": "del ascensor",
    "warehouse": "del almacén",
    "lost city": "de la Ciudad Perdida",
    "sewer works": "de Obras Sanitarias",
    "sewer": "de las cloacas",
    "sewers": "de las cloacas",
    "police safe": "de la caja fuerte policial",
    "safe": "de la caja fuerte",
    "display case": "de la vitrina",
    "watch station": "de la estación de la Guardia",
    "camera control": "del control de cámaras",
    "front door": "de la puerta principal",
    "back door": "de la puerta trasera",
    "basement": "del sótano",
    "storage": "del depósito",
    "storage room": "del cuarto de depósito",
    "office": "de la oficina",
    "kitchen": "de la cocina",
    "courtyard": "del patio",
    "library": "de la biblioteca",
    "chapel": "de la capilla",
    "laboratory": "del laboratorio",
    "lab": "del laboratorio",
    "vault": "de la bóveda",
    "gate": "del portón",
    "garden": "del jardín",
    "tower": "de la torre",
    "prison": "de la prisión",
    "dungeon": "del calabozo",
    "chest": "del cofre",
    "master": "maestra",
}

ARROW_ELEMENT_MAP: dict[str, str] = {
    "acid": "de ácido",
    "ice": "de hielo",
    "fire": "de fuego",
    "water": "de agua",
    "moss": "de musgo",
    "rope": "de cuerda",
    "vine": "de enredadera",
    "gas": "de gas",
    "flash": "de destello",
    "detonation": "de detonación",
    "explosive": "explosiva",
    "necromantic": "nigromántica",
    "noisemaker": "ruidosa",
    "broadhead": "de punta ancha",
}

BOMB_ELEMENT_MAP: dict[str, str] = {
    "ice": "de hielo",
    "fire": "de fuego",
    "smoke": "de humo",
    "flash": "cegadora",
    "gas": "de gas",
    "acid": "de ácido",
}

POTION_EFFECT_MAP: dict[str, str] = {
    "charm": "de encanto",
    "silence": "de silencio",
    "healing": "de curación",
    "invisibility": "de invisibilidad",
    "speed": "de velocidad",
    "breath": "de aliento",
    "slow-fall": "de caída lenta",
    "slowfall": "de caída lenta",
}

LEVEL_MAP: dict[str, str] = {
    "lower level": "Nivel inferior",
    "upper level": "Nivel superior",
    "labs level": "Nivel de laboratorios",
    "main level": "Nivel principal",
    "ground level": "Planta baja",
    "basement level": "Nivel del sótano",
}


def _match_casing(original: str, translated: str) -> str:
    if original.isupper() and any(c.isalpha() for c in original):
        return translated.upper()
    return translated


def try_translate_locally(
    source_en: str,
    glossary_map: dict[str, tuple[str, str]],
    corpus_exact_map: dict[str, str],
) -> tuple[str, str, bool] | None:
    """
    Attempt deterministic, zero-AI translation for simple strings.
    Returns `(translated_es, reason_note, needs_review)` or `None` if text requires Gemini AI.
    """
    raw = source_en.strip()
    if not raw:
        return None

    # Never locally guess long multi-sentence prose (let Gemini handle narrative!)
    if len(raw) > 110 or raw.count(".") >= 2:
        return None

    low = re.sub(r"\s+", " ", raw).lower()
    low_no_punct = low.rstrip("!?.:")

    # 1. Exact Glossary match (e.g. "Taffer!", "Burrick", custom user terms)
    if low_no_punct in glossary_map:
        term_es, g_status = glossary_map[low_no_punct]
        punct = raw[len(raw.rstrip("!?.:")) :]
        res = term_es
        if raw[0].isupper() and res and res[0].islower():
            res = res[0].upper() + res[1:]
        if punct == "!":
            res = f"¡{res}!"
        elif punct == "?":
            res = f"¿{res}?"
        elif punct:
            res = f"{res}{punct}"
        return _match_casing(raw, res), "Diccionario Local (Glosario)", (g_status == "review_default")

    # 2. Exact Base-Game Corpus match by English text (across T1 & T2)
    if low in corpus_exact_map:
        es_val = re.sub(r"\bCoste\b", "Costo", corpus_exact_map[low])
        return _match_casing(raw, es_val), "Diccionario Local (Corpus T1/T2)", False

    # 3. Built-in Thief ES-AR simple dictionary
    if low in SIMPLE_ITEM_DICT:
        return _match_casing(raw, SIMPLE_ITEM_DICT[low]), "Diccionario Local (Ítem/Cartel simple)", False

    # 4. Compositional Patterns
    # 4a. "COOLANT LINE 1" -> "LÍNEA DE REFRIGERANTE 1"
    m = re.match(r"^coolant\s+line\s+(\d+)$", low)
    if m:
        return _match_casing(raw, f"Línea de refrigerante {m.group(1)}"), "Diccionario Local (Patrón placa)", False

    # 4b. "[Tomb] Camera Control - <Level>"
    m = re.match(r"^(?:(tomb|vault|lab|labs|main|security)\s+)?camera\s+control\s*[-–]\s*(.+)$", low)
    if m:
        prefix = m.group(1) or ""
        lvl_raw = m.group(2).strip()
        lvl_es = LEVEL_MAP.get(lvl_raw)
        if lvl_es:
            pref_map = {
                "": "Control de cámaras",
                "tomb": "Control de cámaras de la tumba",
                "vault": "Control de cámaras de la bóveda",
                "lab": "Control de cámaras del laboratorio",
                "labs": "Control de cámaras de laboratorios",
                "main": "Control de cámaras principal",
                "security": "Control de cámaras de seguridad",
            }
            return _match_casing(raw, f"{pref_map[prefix]} - {lvl_es}"), "Diccionario Local (Patrón cámaras)", False

    # 4c. "<Name>'s Key" -> "Llave de <Name>"
    m = re.match(r"^([A-Z][a-zA-Z\-]+(?:\s+[A-Z][a-zA-Z\-]+)?)'s\s+[Kk]ey$", raw)
    if m:
        return f"Llave de {m.group(1)}", "Diccionario Local (Patrón llave personal)", False

    # 4d. "<Place> Key" -> "Llave <place_es>"
    m = re.match(r"^(.+?)\s+key$", low)
    if m:
        place = m.group(1).strip()
        if place in KEY_PLACE_MAP:
            return _match_casing(raw, f"Llave {KEY_PLACE_MAP[place]}"), "Diccionario Local (Patrón llave)", False

    # 4e. "<Element> Arrow"
    m = re.match(r"^([a-z\-]+)\s+arrow$", low)
    if m and m.group(1) in ARROW_ELEMENT_MAP:
        return _match_casing(raw, f"Flecha {ARROW_ELEMENT_MAP[m.group(1)]}"), "Diccionario Local (Patrón flecha)", False

    # 4f. "<Element> Bomb"
    m = re.match(r"^([a-z\-]+)\s+bomb$", low)
    if m and m.group(1) in BOMB_ELEMENT_MAP:
        return _match_casing(raw, f"Bomba {BOMB_ELEMENT_MAP[m.group(1)]}"), "Diccionario Local (Patrón bomba)", False

    # 4g. "Potion of <Effect>"
    m = re.match(r"^potion\s+of\s+([a-z\-]+)$", low)
    if m and m.group(1) in POTION_EFFECT_MAP:
        return _match_casing(raw, f"Poción {POTION_EFFECT_MAP[m.group(1)]}"), "Diccionario Local (Patrón poción)", False

    # 4h. "Captain / Brother / Sister / Lady / Sir / Lord <Name>" (simple title + proper name)
    m = re.match(r"^(Captain|Brother|Sister|Father|Lady|Lord|Sir)\s+([A-Z][a-zA-Z\-]+(?:\s+[A-Z][a-zA-Z\-]+)?)$", raw)
    if m:
        title_map = {
            "Captain": "Capitán",
            "Brother": "Hermano",
            "Sister": "Hermana",
            "Father": "Padre",
            "Lady": "Lady",
            "Lord": "Lord",
            "Sir": "Sir",
        }
        return f"{title_map[m.group(1)]} {m.group(2)}", "Diccionario Local (Título + Nombre)", False

    # 4i. "Bank Draft for 5,000 Gold"
    m = re.match(r"^bank\s+draft\s+for\s+([\d,]+)\s+gold$", low)
    if m:
        amt = m.group(1).replace(",", ".")
        return f"Giro bancario por {amt} de oro", "Diccionario Local (Patrón botín)", False

    # 4j. Single/double-word unknown proper names in OBJNAMES (e.g. "Loredan", "Yilgun", "Lukas Garva")
    # Only if purely Title-Cased alpha words and NOT common English nouns
    if (
        "\n" not in raw
        and re.match(r"^[A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})?$", raw)
        and low not in {"the", "guard", "thief", "noble", "servant", "priest", "mage", "hammer", "sword", "scroll", "note"}
        and len(raw.split()) <= 2
    ):
        # Mark as needs_review=True ("A VER") if doubtful so the human can verify it's indeed a proper name!
        return raw, "Diccionario Local (Posible nombre propio — marcado A VER por seguridad)", True

    return None


def resolve_simple_segments_locally(
    project_id: int,
    category: str = "",
    only_pending: bool = True,
) -> dict[str, Any]:
    """
    Scan pending segments of a project and resolve all simple / deterministic entries using the
    local dictionary, Glossary, and T1/T2 Corpus (zero Gemini API calls!).
    """
    conn = get_conn()
    try:
        # Build glossary & corpus exact maps once
        glossary_map: dict[str, tuple[str, str]] = {}
        for g in conn.execute("SELECT term_en, term_es, status FROM glossary_terms").fetchall():
            glossary_map[g["term_en"].strip().lower()] = (g["term_es"], g["status"])

        corpus_exact_map: dict[str, str] = {}
        for c in conn.execute(
            "SELECT text_en, text_es FROM corpus_entries WHERE category IN ('strings', 'books') AND text_en != '' AND text_es != '' AND LENGTH(text_en) <= 90"
        ).fetchall():
            k = re.sub(r"\s+", " ", c["text_en"].strip()).lower()
            if k not in corpus_exact_map:
                corpus_exact_map[k] = c["text_es"].strip()

        sql = "SELECT * FROM segments WHERE project_id = ? AND is_active_mission = 1"
        params: list[Any] = [project_id]
        if category:
            sql += " AND category = ?"
            params.append(category)
        else:
            sql += " AND category != 'titles'"
        if only_pending:
            sql += " AND status = 'pending'"

        rows = conn.execute(sql, params).fetchall()
        now = utc_now_iso()
        resolved_count = 0
        flagged_review = 0
        propagated_count = 0

        for r in rows:
            hit = try_translate_locally(r["source_en"], glossary_map, corpus_exact_map)
            if not hit:
                continue
            es_txt, note, needs_rev = hit
            flags = []
            if needs_rev:
                flags = [
                    {
                        "term_en": r["source_en"],
                        "term_es": es_txt,
                        "alternatives": [es_txt],
                        "reason": note,
                        "resolved": False,
                    }
                ]
            flags_json = json.dumps(flags, ensure_ascii=False)
            new_status = "needs_review" if needs_rev else "ai_draft"
            nr_int = 1 if needs_rev else 0

            conn.execute(
                """
                UPDATE segments
                SET ai_draft_es = ?,
                    target_es = ?,
                    status = ?,
                    needs_review = ?,
                    review_flags_json = ?,
                    translator_note = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (es_txt, es_txt, new_status, nr_int, flags_json, note, now, r["id"]),
            )
            resolved_count += 1
            if needs_rev:
                flagged_review += 1

            if r["template_group"]:
                propagated_count += propagate_template_group(
                    conn, project_id, r["id"], r["template_group"], es_txt, new_status, nr_int, flags_json
                )

        conn.commit()
        return {
            "resolved_count": resolved_count,
            "flagged_review": flagged_review,
            "propagated_templates": propagated_count,
        }
    finally:
        conn.close()
