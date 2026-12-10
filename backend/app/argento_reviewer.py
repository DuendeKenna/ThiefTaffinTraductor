"""
Native Lore-Aware Argentine Spanish Auditor ("Revisor Argento").

Scans already-translated segments in a project and flags non-Argentine forms
(neutral MT defaults like `aquí`/`allí`, tuteo pronouns & verbs, peninsular idioms,
anachronistic modern lunfardo, or untranslated Thief slang) as `"A VER"` with
structured `review_flags` and 1-click Rioplatense suggestions.

Respects Thief lore: skips tuteo/plural checks on Hammerite/Mechanist liturgical
scriptures (`thou`/`thy`/`thee`/`-eth` or `hammerite_liturgical` register).
"""

from __future__ import annotations

import json
import re
from typing import Any

from .db import get_conn, utc_now_iso
from .replacements import apply_replacement_rules, list_replacement_rules

_ARCHAIC_SOURCE_RE = re.compile(
    r"\b(?:thou|thee|thy|thine|hath|dost|doth|shalt|art|ye|brethren)\b"
    r"|\b[a-z]{3,}(?:eth|est)\b",
    re.IGNORECASE,
)

# Verbs/adjectives ending in -eth/-est in modern English that are NOT archaic
_NON_ARCHAIC_ETH_EST_RE = re.compile(
    r"^(?:best|test|rest|west|east|chest|guest|crest|nest|vest|pest|fest|jest|"
    r"quest|zest|interest|forest|harvest|honest|modest|newest|oldest|largest|"
    r"smallest|highest|lowest|fastest|slowest|closest|nearest|greatest|latest|"
    r"finest|purest|safest|richest|poorest|darkest|brightest|coldest|warmest|"
    r"hardest|softest|deepest|longest|shortest|strongest|weakest|sweetest|"
    r"teeth|death|breath|beneath|underneath|twentieth|thirtieth|fortieth|"
    r"fiftieth|sixtieth|seventieth|eightieth|ninetieth)$",
    re.IGNORECASE,
)


def _is_liturgical_segment(source_en: str, register_hint: str) -> bool:
    if (register_hint or "").strip().lower() == "hammerite_liturgical":
        return True
    src = source_en or ""
    if re.search(r"\b(?:thou|thee|thy|thine|hath|dost|doth|shalt|brethren)\b", src, re.IGNORECASE):
        return True
    for m in _ARCHAIC_SOURCE_RE.findall(src):
        if not _NON_ARCHAIC_ETH_EST_RE.match(m):
            return True
    return False


def _match_case(sample: str, suggestion: str) -> str:
    if not sample or not suggestion:
        return suggestion
    if sample.isupper() and len(sample) > 1:
        return suggestion.upper()
    if sample[0].isupper():
        return suggestion[0].upper() + suggestion[1:]
    return suggestion[0].lower() + suggestion[1:]


# (compiled regex, group_idx, suggestions, reason)
_ALWAYS_RULES: list[tuple[re.Pattern[str], int, list[str], str]] = [
    (
        re.compile(r"\b(coger|coge|coges|cogió|cogieron|cogiendo|cogido|cojas|cogeré|cogerá)\b", re.IGNORECASE),
        1,
        ["agarrar", "tomar"],
        "Verbo peninsular 'coger' en vez de 'agarrar / tomar'",
    ),
    (
        re.compile(r"\b(costes)\b", re.IGNORECASE),
        1,
        ["costos"],
        "Uso peninsular 'costes' en vez de 'costos'",
    ),
    (
        re.compile(r"\b(coste)\b", re.IGNORECASE),
        1,
        ["costo"],
        "Uso peninsular 'coste' en vez de 'costo'",
    ),
    (
        re.compile(r"\b(chaval(?:es|a|as)?)\b", re.IGNORECASE),
        1,
        ["pibe", "muchacho", "chico"],
        "Jerga peninsular 'chaval'",
    ),
    (
        re.compile(r"\b(enfadar(?:se|me|te|nos)?|enfadad[oa]s?|enfadas|enfada|enfadé|enfadó)\b", re.IGNORECASE),
        1,
        ["enojarse", "enojado", "enojás"],
        "Uso peninsular 'enfadar(se)' en vez de 'enojar(se)'",
    ),
    (
        re.compile(r"\b((?:echar(?:é|ás|á|emos|án)?|echo|echas|echa|echamos|echaba|eché)\s+de\s+menos)\b", re.IGNORECASE),
        1,
        ["extrañar", "extraño", "extrañás"],
        "Giro peninsular 'echar de menos' en vez de 'extrañar'",
    ),
    (
        re.compile(r"\b((?:date|darse|darme|darte)\s+prisa)\b", re.IGNORECASE),
        1,
        ["apurate", "apurarse"],
        "Giro neutro/peninsular 'darse prisa' en vez de 'apurarse'",
    ),
    (
        re.compile(r"(?:^|[.!?¡¿]\s*)(Vale)(?=[,.!?])"),
        1,
        ["Dale", "Está bien", "De acuerdo"],
        "Muletilla peninsular 'Vale'",
    ),
    (
        re.compile(r",\s*(tío)(?=[.!?])", re.IGNORECASE),
        1,
        ["che", "viejo", "amigo"],
        "Vocativo peninsular 'tío'",
    ),
    (
        re.compile(r"\b(joder|gilipollas|hostias?)\b", re.IGNORECASE),
        1,
        ["maldición", "carajo", "idiota"],
        "Exclamación o insulto peninsular",
    ),
    (re.compile(r"\b(ordenador(?:es)?)\b", re.IGNORECASE), 1, ["máquina", "computadora"], "Vocabulario peninsular ('ordenador')"),
    (re.compile(r"\b(patatas?)\b", re.IGNORECASE), 1, ["papa", "papas"], "Vocabulario peninsular ('patata' en vez de 'papa')"),
    (re.compile(r"\b(zumos?)\b", re.IGNORECASE), 1, ["jugo", "jugos"], "Vocabulario peninsular ('zumo' en vez de 'jugo')"),
    (re.compile(r"\b(cerillas?)\b", re.IGNORECASE), 1, ["fósforo", "fósforos"], "Vocabulario peninsular ('cerilla' en vez de 'fósforo')"),
    (re.compile(r"\b(gafas)\b", re.IGNORECASE), 1, ["anteojos", "lentes"], "Vocabulario peninsular ('gafas' en vez de 'anteojos / lentes')"),
    (re.compile(r"\b(emparedados?)\b", re.IGNORECASE), 1, ["sándwich", "pan relleno"], "Calco neutro ('emparedado')"),
    (re.compile(r"\b(camarer[oa]s?)\b", re.IGNORECASE), 1, ["mozo", "tabernero", "posadero"], "Vocabulario neutro/peninsular ('camarero' en vez de 'mozo / tabernero')"),
    (re.compile(r"\b(melocot(?:ón|ones))\b", re.IGNORECASE), 1, ["durazno", "duraznos"], "Vocabulario peninsular ('melocotón' en vez de 'durazno')"),
    (re.compile(r"\b(fresas?)\b", re.IGNORECASE), 1, ["frutilla", "frutillas"], "Vocabulario neutro/peninsular ('fresa' en vez de 'frutilla')"),
    (re.compile(r"\b(guisantes?)\b", re.IGNORECASE), 1, ["arveja", "arvejas"], "Vocabulario neutro/peninsular ('guisante' en vez de 'arveja')"),
    (re.compile(r"\b(cacahuetes?)\b", re.IGNORECASE), 1, ["maní"], "Vocabulario neutro/peninsular ('cacahuete' en vez de 'maní')"),
    (
        re.compile(r"\b(chabón|chabones|bolud[oa]s?|pelotud[oa]s?|bondi|celular|flashear|flasheaste|recopado|zarpad[oa])\b", re.IGNORECASE),
        1,
        [],
        "Lunfardo moderno anacrónico que rompe la ambientación oscura de Thief",
    ),
    (
        re.compile(r"\b(taffers?)\b", re.IGNORECASE),
        1,
        ["tafer", "tafers"],
        "Slang 'taffer' sin adaptar al lore ('tafer')",
    ),
    (
        re.compile(r"\b(taffin'?|taffing)\b", re.IGNORECASE),
        1,
        ["tafo", "tafeando"],
        "Slang 'taffin/taffing' sin adaptar al lore ('tafo')",
    ),
]

_NON_LITURGICAL_SIMPLE_RULES: list[tuple[re.Pattern[str], int, list[str], str]] = [
    (
        re.compile(r"\b(aquí)\b", re.IGNORECASE),
        1,
        ["acá"],
        "Adverbio neutro 'aquí' en vez del rioplatense 'acá'",
    ),
    (
        re.compile(r"\b(allí)\b", re.IGNORECASE),
        1,
        ["allá", "ahí"],
        "Adverbio neutro 'allí' en vez de 'allá / ahí'",
    ),
    (
        # Only accented tú/Ú so possessive "tu/Tu" is never flagged
        re.compile(r"(?<![A-Za-zÁÉÍÓÚáéíóúÑñ])(tú)(?![A-Za-zÁÉÍÓÚáéíóúÑñ])", re.IGNORECASE),
        1,
        ["vos"],
        "Pronombre de tuteo 'tú' en vez de 'vos'",
    ),
    (
        re.compile(r"\b(contigo)\b", re.IGNORECASE),
        1,
        ["con vos"],
        "Forma de tuteo 'contigo' en vez de 'con vos'",
    ),
    (
        re.compile(r"\b(vosotr[oa]s)\b", re.IGNORECASE),
        1,
        ["ustedes"],
        "Plural peninsular 'vosotros' en vez de 'ustedes'",
    ),
    (
        re.compile(r"\b(vuestr[oa]s?)\b(?!\s+(?:Merced|Excelencia|Señoría|Gracia|Majestad|Alteza|Santidad))", re.IGNORECASE),
        1,
        ["su", "de ustedes"],
        "Posesivo peninsular 'vuestro' fuera de tratamiento solemne/nobiliario",
    ),
    (
        re.compile(r"\b(?!seis\b|dieciséis\b|veintiséis\b|beis\b)([a-záéíóúñ]{3,}(?:áis|éis|asteis|isteis|abais))\b", re.IGNORECASE),
        1,
        [],
        "Conjugación peninsular de 'vosotros' (usar 'ustedes')",
    ),
]

_PREP_TI_RE = re.compile(
    r"\b(a|de|para|por|sin|en|contra|hacia|sobre|ante)\s+(ti)\b",
    re.IGNORECASE,
)

_HAS_PARTICIPLE_MAP: dict[str, str] = {
    "visto": "viste",
    "hecho": "hiciste",
    "estado": "estuviste",
    "ido": "fuiste",
    "venido": "viniste",
    "dicho": "dijiste",
    "sido": "fuiste",
    "podido": "pudiste",
    "tenido": "tuviste",
    "querido": "quisiste",
    "sabido": "supiste",
    "oído": "oíste",
    "escuchado": "escuchaste",
    "encontrado": "encontraste",
    "traído": "trajiste",
    "llegado": "llegaste",
    "entrado": "entraste",
    "salido": "saliste",
    "muerto": "moriste",
    "matado": "mataste",
    "robado": "robaste",
    "perdido": "perdiste",
    "dejado": "dejaste",
    "hablado": "hablaste",
    "abierto": "abriste",
    "puesto": "pusiste",
    "escrito": "escribiste",
    "roto": "rompiste",
    "vuelto": "volviste",
    "logrado": "lograste",
    "tomado": "tomaste",
}

_HAS_PARTICIPLE_RE = re.compile(
    r"\b(has\s+(" + "|".join(_HAS_PARTICIPLE_MAP.keys()) + r"))\b",
    re.IGNORECASE,
)

# Zero-homograph present indicative tuteo verbs -> exact voseo equivalent
_TUTEO_VERBS_MAP: dict[str, str] = {
    "tienes": "tenés",
    "puedes": "podés",
    "quieres": "querés",
    "sabes": "sabés",
    "debes": "debés",
    "crees": "creés",
    "vienes": "venís",
    "dices": "decís",
    "haces": "hacés",
    "eres": "sos",
    "piensas": "pensás",
    "entiendes": "entendés",
    "recuerdas": "recordás",
    "prefieres": "preferís",
    "sientes": "sentís",
    "duermes": "dormís",
    "mueres": "morís",
    "sigues": "seguís",
    "consigues": "conseguís",
    "pides": "pedís",
    "sirves": "servís",
    "oyes": "oís",
    "traes": "traés",
    "conoces": "conocés",
    "pareces": "parecés",
    "mereces": "merecés",
    "ofreces": "ofrecés",
    "agradeces": "agradecés",
    "perteneces": "pertenecés",
    "reconoces": "reconocés",
    "mueves": "movés",
    "vuelves": "volvés",
    "devuelves": "devolvés",
    "resuelves": "resolvés",
    "encuentras": "encontrás",
    "muestras": "mostrás",
    "necesitas": "necesitás",
    "intentas": "intentás",
    "hablas": "hablás",
    "escuchas": "escuchás",
    "dejas": "dejás",
    "llegas": "llegás",
    "entras": "entrás",
    "logras": "lográs",
    "aceptas": "aceptás",
    "olvidas": "olvidás",
    "imaginas": "imaginás",
    "supones": "suponés",
    "temes": "temés",
    "comes": "comés",
    "bebes": "tomás",
    "corres": "corrés",
    "abres": "abrís",
    "subes": "subís",
    "vives": "vivís",
    "escribes": "escribís",
    "recibes": "recibís",
    "decides": "decidís",
    "permites": "permitís",
    "existes": "existís",
    "insistes": "insistís",
    "descubres": "descubrís",
    "sufres": "sufrís",
    "cumples": "cumplís",
    "buscas": "buscás",
    "salvas": "salvás",
    "matas": "matás",
    "robas": "robás",
    "miras": "mirás",
    "llevas": "llevás",
    "estás": "estás",  # identical, excluded below
}
_TUTEO_VERBS_MAP.pop("estás", None)

_TUTEO_VERBS_RE = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in _TUTEO_VERBS_MAP) + r")\b",
    re.IGNORECASE,
)

_ENCLITIC_IMPERATIVES_MAP: dict[str, str] = {
    "fíjate": "fijate",
    "llévate": "llevate",
    "llévalo": "llevalo",
    "llévala": "llevala",
    "llévalos": "llevalos",
    "llévalas": "llevalas",
    "métete": "metete",
    "quédate": "quedate",
    "escóndete": "escondete",
    "asegúrate": "asegurate",
    "acércate": "acercate",
    "aléjate": "alejate",
    "cuídate": "cuidate",
    "olvídate": "olvidate",
    "prepárate": "preparate",
    "apúrate": "apurate",
    "ocúpate": "ocupate",
    "dirígete": "dirigite",
    "encárgate": "encargate",
    "deshazte": "deshacete",
    "detente": "detenete",
    "mantente": "mantenete",
    "vete": "andate",
    "hazlo": "hacelo",
    "hazla": "hacela",
    "hazme": "haceme",
    "ponlo": "ponelo",
    "ponla": "ponela",
    "dime": "decime",
    "dile": "decile",
    "dinos": "decinos",
    "tómalo": "tomalo",
    "tómala": "tomala",
    "agárrate": "agarrate",
    "agárralo": "agarralo",
    "míralo": "miralo",
    "mírala": "mirala",
    "mírame": "mirame",
    "escúchame": "escuchame",
    "escúchalo": "escuchalo",
    "ayúdame": "ayudame",
    "ayúdalo": "ayudalo",
    "sígueme": "seguime",
    "síguelo": "seguilo",
    "síguela": "seguila",
    "búscalo": "buscalo",
    "búscala": "buscala",
    "encuéntralo": "encontralo",
    "encuéntrala": "encontrala",
    "róbalo": "robalo",
    "róbala": "robala",
    "mátalo": "matalo",
    "mátala": "matala",
    "ábrelo": "abrilo",
    "ábrela": "abrila",
    "ciérralo": "cerralo",
    "ciérrala": "cerrala",
    "léelo": "leelo",
    "léela": "leela",
    "sácalo": "sacalo",
    "sácala": "sacala",
    "sácame": "sacame",
    "déjame": "dejame",
    "déjalo": "dejalo",
    "déjala": "dejala",
    "cuéntame": "contame",
    "cuéntale": "contale",
    "muéstrame": "mostrame",
    "muéstrale": "mostrale",
    "recuérdame": "recordame",
    "perdóname": "perdoname",
    "discúlpame": "disculpame",
    "infíltrate": "infiltrate",
    "mantén": "mantené",
    "detén": "detené",
    "obtén": "obtené",
}

_ENCLITIC_IMPERATIVES_RE = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in _ENCLITIC_IMPERATIVES_MAP) + r")\b",
    re.IGNORECASE,
)

_CONTEXTUAL_IMPERATIVE_RULES: list[tuple[re.Pattern[str], int, list[str], str]] = [
    (
        re.compile(r"(?:^|[.!?¡¿;:\n—–-]\s*)(Haz)\b(?!\s+de\s+luz)", re.IGNORECASE),
        1,
        ["Hacé"],
        "Imperativo de tuteo 'Haz' en vez del voseo 'Hacé'",
    ),
    (
        re.compile(r"(?:^|[.!?¡¿;:\n—–-]\s*)(Pon)\b", re.IGNORECASE),
        1,
        ["Poné"],
        "Imperativo de tuteo 'Pon' en vez del voseo 'Poné'",
    ),
    (
        re.compile(
            r"(?:^|[.!?¡¿;:\n—–-]\s*)(Ve)\s+(?=a\b|al\b|hacia\b|por\b|con\b|tras\b|hasta\b|directo\b)",
            re.IGNORECASE,
        ),
        1,
        ["Andá"],
        "Imperativo de tuteo 'Ve' en vez del voseo 'Andá'",
    ),
    (
        re.compile(
            r"(?:^|[.!?¡¿;:\n—–-]\s*)(Sal)\s+(?=de\b|del\b|por\b|a\b|al\b|ya\b|rápido\b|vivo\b)",
            re.IGNORECASE,
        ),
        1,
        ["Salí"],
        "Imperativo de tuteo 'Sal' en vez del voseo 'Salí'",
    ),
    (
        re.compile(
            r"(?:^|[.!?¡¿;:\n—–-]\s*)(Ven)\s+(?=acá\b|aquí\b|conmigo\b|rápido\b|pronto\b|ya\b|a\b)",
            re.IGNORECASE,
        ),
        1,
        ["Vení"],
        "Imperativo de tuteo 'Ven' en vez del voseo 'Vení'",
    ),
    (
        re.compile(r"\b(ten)\s+(?=cuidado\b|presente\b|en\s+cuenta\b|paciencia\b|calma\b)", re.IGNORECASE),
        1,
        ["tené"],
        "Imperativo de tuteo 'ten ...' en vez de 'tené ...'",
    ),
]

_GOAL_IMPERATIVES_MAP: dict[str, str] = {
    "encuentra": "encontrá",
    "consigue": "conseguí",
    "roba": "robá",
    "busca": "buscá",
    "evita": "evitá",
    "escapa": "escapá",
    "regresa": "regresá",
    "vuelve": "volvé",
    "abre": "abrí",
    "descubre": "descubrí",
    "investiga": "investigá",
    "averigua": "averiguá",
    "recupera": "recuperá",
    "localiza": "localizá",
    "elimina": "eliminá",
    "entra": "entrá",
    "llega": "llegá",
    "lleva": "llevá",
    "trae": "traé",
    "toma": "tomá",
    "recoge": "agarrá",
    "reúne": "reuní",
    "destruye": "destruí",
    "lee": "leé",
}

_GOAL_IMPERATIVES_RE = re.compile(
    r"(?:^|[.!?¡¿;:\n—–-]\s*)(" + "|".join(re.escape(k) for k in _GOAL_IMPERATIVES_MAP) + r")\b",
    re.IGNORECASE,
)


def audit_text_argento(
    source_en: str,
    target_es: str,
    category: str = "",
    register_hint: str = "",
) -> list[dict[str, Any]]:
    """
    Inspect `target_es` and return review_flags highlighting non-Argentine forms.
    Skips tuteo/plural rules on archaic Hammerite/Mechanist liturgy.
    """
    text = (target_es or "").strip()
    if not text:
        return []

    flags: list[dict[str, Any]] = []
    seen_terms: set[str] = set()

    def add_flag(matched: str, alts: list[str], reason: str) -> None:
        key = matched.strip().lower()
        if not key or key in seen_terms or len(flags) >= 8:
            return
        seen_terms.add(key)
        flags.append(
            {
                "term_en": "Revisor Argento",
                "term_es": matched,
                "alternatives": [_match_case(matched, a) for a in alts],
                "reason": reason,
                "resolved": False,
            }
        )

    # 1. Rules active in every register (peninsular lexicon, anachronistic lunfardo, untranslated slang)
    for rx, grp, alts, reason in _ALWAYS_RULES:
        for m in rx.finditer(text):
            add_flag(m.group(grp), alts, reason)

    if _is_liturgical_segment(source_en, register_hint):
        return flags

    # 2. Non-liturgical neutral/tuteo/peninsular rules
    for rx, grp, alts, reason in _NON_LITURGICAL_SIMPLE_RULES:
        for m in rx.finditer(text):
            add_flag(m.group(grp), alts, reason)

    for m in _PREP_TI_RE.finditer(text):
        prep = m.group(1)
        add_flag(m.group(0), [f"{prep} vos"], f"Forma de tuteo '{m.group(0)}' en vez de '{prep.lower()} vos'")

    for m in _HAS_PARTICIPLE_RE.finditer(text):
        part = m.group(2).lower()
        repl = _HAS_PARTICIPLE_MAP.get(part)
        if repl:
            add_flag(
                m.group(1),
                [repl],
                f"Pretérito compuesto de tuteo '{m.group(1)}' (en argento se prefiere '{repl}')",
            )

    for m in _TUTEO_VERBS_RE.finditer(text):
        word = m.group(1)
        repl = _TUTEO_VERBS_MAP.get(word.lower())
        if repl:
            add_flag(
                word,
                [repl],
                f"Verbo en tuteo '{word}' en vez del voseo '{_match_case(word, repl)}'",
            )

    for m in _ENCLITIC_IMPERATIVES_RE.finditer(text):
        word = m.group(1)
        repl = _ENCLITIC_IMPERATIVES_MAP.get(word.lower())
        if repl:
            add_flag(
                word,
                [repl],
                f"Imperativo con acento de tuteo '{word}' en vez del voseo '{_match_case(word, repl)}'",
            )

    for rx, grp, alts, reason in _CONTEXTUAL_IMPERATIVE_RULES:
        for m in rx.finditer(text):
            add_flag(m.group(grp), alts, reason)

    if category == "goals":
        for m in _GOAL_IMPERATIVES_RE.finditer(text):
            word = m.group(1)
            repl = _GOAL_IMPERATIVES_MAP.get(word.lower())
            if repl:
                add_flag(
                    word,
                    [repl],
                    f"Objetivo de misión en tuteo '{word}' en vez del voseo '{_match_case(word, repl)}'",
                )

    return flags


def audit_project_argento(project_id: int, category: str = "") -> dict[str, Any]:
    """
    Scan all translated active segments in `project_id` and mark non-Argentine segments as `"A VER"`.
    Re-evaluates previously added `"Revisor Argento"` flags cleanly without erasing manual/glossary flags.
    """
    conn = get_conn()
    try:
        active_rules = list_replacement_rules(conn=conn, only_enabled=True)
        sql = """
            SELECT id, category, register_hint, source_en, target_es, status, needs_review, review_flags_json
            FROM segments
            WHERE project_id = ?
              AND is_active_mission = 1
              AND TRIM(target_es) != ''
              AND NOT (category = 'subtitles' AND LOWER(entry_key) LIKE 'movie/%')
        """
        params: list[Any] = [project_id]
        if category.strip():
            sql += " AND category = ?"
            params.append(category.strip())

        rows = conn.execute(sql, params).fetchall()
        now = utc_now_iso()
        flagged_segments = 0
        total_flags = 0
        resolved_previous = 0

        for r in rows:
            try:
                old_flags = json.loads(r["review_flags_json"] or "[]")
            except Exception:
                old_flags = []

            # Once a segment transitions from "A VER" to approved, do not re-flag it on subsequent audits
            if r["status"] == "approved" and not r["needs_review"] and any(f.get("resolved") for f in old_flags):
                continue

            effective_es = apply_replacement_rules(
                r["target_es"], rules=active_rules, category=r["category"]
            )
            new_argento_flags = audit_text_argento(
                source_en=r["source_en"],
                target_es=effective_es,
                category=r["category"],
                register_hint=r["register_hint"] or "",
            )

            kept_other = [f for f in old_flags if f.get("term_en") != "Revisor Argento"]
            had_prev_argento = len(kept_other) < len(old_flags)

            if new_argento_flags:
                merged = kept_other + new_argento_flags
                conn.execute(
                    """
                    UPDATE segments
                    SET needs_review = 1,
                        status = 'needs_review',
                        review_flags_json = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (json.dumps(merged, ensure_ascii=False), now, r["id"]),
                )
                flagged_segments += 1
                total_flags += len(new_argento_flags)
            elif had_prev_argento:
                next_nr = 1 if kept_other else 0
                next_status = r["status"]
                if not kept_other and r["status"] == "needs_review":
                    next_status = "approved"
                conn.execute(
                    """
                    UPDATE segments
                    SET needs_review = ?,
                        status = ?,
                        review_flags_json = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (next_nr, next_status, json.dumps(kept_other, ensure_ascii=False), now, r["id"]),
                )
                resolved_previous += 1

        conn.commit()
        return {
            "scanned_count": len(rows),
            "flagged_segments": flagged_segments,
            "total_flags": total_flags,
            "resolved_previous": resolved_previous,
        }
    finally:
        conn.close()
