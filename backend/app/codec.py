"""
Thief 1 & Thief 2 (NewDark / MXPack-Thief) Binary Character Codec & Gameplay Validator.

Reverse-engineered directly from C:\\MXP.dev\\MXPack-Thief font tables:
- UI & Subtitles (`FONTAA*.FON`, chars 32..239):
    0x82 = é, 0x90 = É, 0xa0 = á, 0xa1 = í, 0xa2 = ó, 0xa3 = ú,
    0xa4 = Ñ (width 21), 0xa5 = ñ (width 15), 0x81 = ü, 0x9a = Ü, 0xbf = ¿ (width 10).
    Note: 0xa8, 0xad, 0xb5, 0xd6, 0xe0, 0xe9 are 5px missing-glyph boxes!
- Books / Readables (`books/**/TEXTFONT.FON`, chars 32..225):
    Same accented vowels & swapped ñ/Ñ (0xa5=ñ, 0xa4=Ñ), EXCEPT 0xbf/0xa8/0xad have
    1-3px dummy widths (no inverted ¿ or ¡ in parchment/ledger fonts).
"""

from __future__ import annotations

import re
from typing import Literal

TargetKind = Literal["book", "ui", "subtitle", "srt"]

# Exact byte -> Unicode map for Clan DLAN / MXPack-Thief Spanish .FON files
THIEF_MXP_BYTE_TO_CHAR: dict[int, str] = {
    0x81: "ü",
    0x82: "é",
    0x90: "É",
    0x97: "—",
    0x9A: "Ü",
    0xA0: "á",
    0xA1: "í",
    0xA2: "ó",
    0xA3: "ú",
    0xA4: "Ñ",  # Swapped in Thief Spanish .FON!
    0xA5: "ñ",  # Swapped in Thief Spanish .FON!
    0xA8: "¿",  # Present in some legacy CP850 .srt files
    0xAD: "¡",  # Present in some legacy CP850 .srt files
    0xBF: "¿",  # Actual inverted question mark glyph in FONTAA*.FON
}

# Unicode -> byte map for encoding into Thief-MXP-ES
THIEF_MXP_CHAR_TO_BYTE: dict[str, int] = {
    "ü": 0x81,
    "é": 0x82,
    "É": 0x90,
    "Ü": 0x9A,
    "á": 0xA0,
    "í": 0xA1,
    "ó": 0xA2,
    "ú": 0xA3,
    "Ñ": 0xA4,
    "ñ": 0xA5,
}

# Pre-normalization before encoding to Dark Engine fonts
TYPOGRAPHIC_REPLACEMENTS: dict[str, str] = {
    "“": '"',
    "”": '"',
    "«": '"',
    "»": '"',
    "‘": "'",
    "’": "'",
    "—": "-",
    "–": "-",
    "…": "...",
    "\u00a0": " ",
    # Uppercase accented vowels without glyphs in CP437-based .FON files:
    "Á": "A",
    "Í": "I",
    "Ó": "O",
    "Ú": "U",
    "À": "A",
    "È": "E",
    "Ì": "I",
    "Ò": "O",
    "Ù": "U",
    "à": "á",
    "è": "é",
    "ì": "í",
    "ò": "ó",
    "ù": "ú",
}

# Characteristic byte values that appear frequently in Thief-MXP-ES Spanish files
# (0x82='é', 0xA0='á', 0xA1='í', 0xA2='ó', 0xA3='ú', 0xA5='ñ')
_MXP_SIGNATURE_BYTES = {0x82, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5}


def looks_like_thief_mxp_spanish(raw: bytes, source_hint: str = "") -> bool:
    """Heuristically detect whether raw bytes use the Thief-MXP-ES CP850-swapped encoding."""
    hint_lower = source_hint.lower()
    non_ascii = [b for b in raw if b >= 0x80]
    if not non_ascii:
        return False

    if any(k in hint_lower for k in ("spanish", "patches", "tgpatch")):
        return True

    # In CP1252 English, 0xA0 (NBSP), 0x82 (‚), 0xA2 (¢), 0xA5 (¥) almost never appear inside words.
    sig_hits = 0
    for i, b in enumerate(raw):
        if b in _MXP_SIGNATURE_BYTES:
            prev_alpha = i > 0 and (65 <= raw[i - 1] <= 90 or 97 <= raw[i - 1] <= 122)
            next_alpha = i + 1 < len(raw) and (65 <= raw[i + 1] <= 90 or 97 <= raw[i + 1] <= 122)
            if prev_alpha or next_alpha:
                sig_hits += 1
    return sig_hits >= 2


def decode_thief_bytes(raw: bytes, source_hint: str = "") -> tuple[str, str]:
    """
    Decode bytes from a Thief 1/2 resource file into clean Unicode UTF-8 text.
    Returns (decoded_text, detected_encoding_name).
    """
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", errors="replace"), "utf-8-bom"

    # Check if valid UTF-8 with non-ASCII multibyte sequences
    if any(b >= 0x80 for b in raw):
        try:
            decoded_utf8 = raw.decode("utf-8")
            return decoded_utf8, "utf-8"
        except UnicodeDecodeError:
            pass

    if looks_like_thief_mxp_spanish(raw, source_hint):
        out_chars: list[str] = []
        for b in raw:
            if b < 0x80:
                out_chars.append(chr(b))
            elif b in THIEF_MXP_BYTE_TO_CHAR:
                out_chars.append(THIEF_MXP_BYTE_TO_CHAR[b])
            else:
                out_chars.append(bytes([b]).decode("cp850", errors="replace"))
        return "".join(out_chars), "thief-mxp-es"

    return raw.decode("cp1252", errors="replace"), "cp1252"


def normalize_for_thief_font(text: str, target_kind: TargetKind = "book") -> str:
    """
    Prepare Unicode Spanish text for Dark Engine's bitmap .FON glyph table:
    - Normalizes smart quotes, dashes, and unsupported uppercase accents (Á, Í, Ó, Ú -> A, I, O, U).
    - Strips '¡' in all game formats (0xAD is a 5px box; 0xA1 is 'í').
    - Keeps '¿' (0xBF) in UI/Subtitles (`FONTAA*.FON`), strips '¿' in Books (`TEXTFONT.FON` lacks 0xBF).
    """
    res = text
    for src, dst in TYPOGRAPHIC_REPLACEMENTS.items():
        if src in res:
            res = res.replace(src, dst)

    # Book fonts normally top out at basic uppercase without É in some custom FM fonts;
    # keep É in UI/subtitles, normalize É -> E in books for maximum custom-font safety.
    if target_kind == "book":
        res = res.replace("É", "E").replace("Ü", "U")
        res = res.replace("¡", "").replace("¿", "")
    else:
        # FONTAA*.FON supports É (0x90), Ü (0x9A), and ¿ (0xBF), but NOT ¡
        res = res.replace("¡", "")

    return res


def encode_thief_spanish(text: str, target_kind: TargetKind = "book") -> bytes:
    """
    Encode clean Unicode Spanish into exact binary bytes for Thief 1 & Thief 2 (MXPack-Thief).
    Guaranteed zero missing-glyph boxes in NewDark.
    """
    cleaned = normalize_for_thief_font(text, target_kind=target_kind)
    buf = bytearray()
    for ch in cleaned:
        code = ord(ch)
        if code < 0x80:
            buf.append(code)
        elif ch in THIEF_MXP_CHAR_TO_BYTE:
            buf.append(THIEF_MXP_CHAR_TO_BYTE[ch])
        elif ch == "¿" and target_kind != "book":
            buf.append(0xBF)
        else:
            # Fallback: strip diacritics or encode ASCII-safe
            fallback = (
                ch.replace("ç", "c")
                .replace("Ç", "C")
                .encode("cp1252", errors="replace")
            )
            buf.extend(b if b < 0x80 else ord("?") for b in fallback)
    return bytes(buf)


_NUMBER_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9])(\d+(?:[.,]\d+)*)(?=(?:g|gp|st|nd|rd|th|am|pm)?(?![A-Za-z0-9]))",
    re.IGNORECASE,
)


def extract_significant_numbers(text: str) -> list[str]:
    """Extract normalized numeric tokens (e.g., '2,400' / '2.400g' -> '2400', '15274' -> '15274')."""
    nums: list[str] = []
    for m in _NUMBER_TOKEN_RE.findall(text):
        # Normalize thousands separators like 5,000, 2.400, or 1.200.000
        if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", m):
            norm = m.replace(".", "").replace(",", "")
        else:
            norm = m
        nums.append(norm)
    return nums


def validate_segment_gameplay(
    source_en: str,
    target_es: str,
    category: str,
    key: str = "",
) -> list[dict[str, str]]:
    """
    Validate gameplay-critical invariants on a translated segment:
    1. Keypad codes, loot amounts, dates, or room numbers preserved.
    2. Book page length overflow check (Thief's Page_N does not scroll vertically).
    3. Empty translation when source is non-empty.
    """
    issues: list[dict[str, str]] = []
    if not source_en.strip():
        return issues
    if not target_es.strip():
        issues.append({
            "level": "warning",
            "code": "empty_translation",
            "message": "La traducción está vacía mientras que el original tiene texto.",
        })
        return issues

    # 1. Numeric / puzzle code check (2+ digit numbers are critical puzzle/loot/keypad codes; 1-digit is mild warning)
    src_nums = extract_significant_numbers(source_en)
    dst_nums = extract_significant_numbers(target_es)
    missing_nums = [n for n in src_nums if n not in dst_nums]
    if missing_nums:
        has_critical_code = any(len(n) >= 2 for n in missing_nums)
        issues.append({
            "level": "error" if has_critical_code else "warning",
            "code": "missing_number",
            "message": f"Número o código ausente en la traducción: {', '.join(missing_nums)}",
        })

    # 2. Book page overflow warning
    if category == "books" and key.lower().startswith("page_"):
        src_len = len(source_en)
        dst_len = len(target_es)
        dst_lines = target_es.count("\n") + 1
        if src_len >= 380 and dst_len > int(src_len * 1.32):
            issues.append({
                "level": "warning",
                "code": "page_overflow_risk",
                "message": (
                    f"Riesgo de desborde visual en página de libro ({dst_len} caract. vs {src_len} orig.). "
                    "En Thief las páginas no tienen scroll vertical; verificá que entre bien."
                ),
            })
        elif dst_lines > 20:
            issues.append({
                "level": "warning",
                "code": "too_many_lines",
                "message": f"La página tiene {dst_lines} líneas; podría cortarse abajo en pergaminos chicos.",
            })

    return issues
