"""
Parsers & Lossless Rebuilders for Dark Engine (Thief 1 / Thief 2 / NewDark) files:
- `.STR` files (`books/*.str`, `strings/*.str`, `intrface/**/*.str`)
- `.SUB` files (`SUB1` NewDark subtitle format)
- `.SRT` files (movie subtitle files)
- `.NUT` Squirrel scripts (read-only scan for `DarkUI.TextMessage` HUD strings)
- Template Group detector (e.g. randomized keypad books `15274.str`..`83625.str`)
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Literal

from .codec import TargetKind, decode_thief_bytes, encode_thief_spanish

# Keys inside .STR files that are engine directives, NOT translatable prose
NON_TRANSLATABLE_BOOK_KEY_RE = re.compile(
    r"^(text_color|page_\d+_decal_\d+|bg_color)$", re.IGNORECASE
)
NON_TRANSLATABLE_FILE_NAMES = {"missflag.str", "bindcmds.str", "playcmd.str"}


@dataclass
class ParsedStrEntry:
    key: str
    value: str
    translatable: bool = True
    # Exact character span of the quoted literal (including surrounding quotes) in decoded file text
    quote_start: int = 0
    quote_end: int = 0
    line_number: int = 1


@dataclass
class ParsedStrFile:
    raw_decoded: str
    detected_encoding: str
    entries: list[ParsedStrEntry] = field(default_factory=list)


# Matches `key_name : "value"` supporting:
# - optional whitespace/tabs around `:`
# - backslash line continuations `\` + newline inside quotes
# - escaped quotes `\"` inside quotes
# - literal newlines inside quotes
_STR_ENTRY_RE = re.compile(
    r"(?m)^[ \t]*([A-Za-z0-9_.\-]+)[ \t]*:[ \t]*(\"(?:\\.|[^\"\\])*\")"
)


def _unescape_str_literal(quoted: str) -> str:
    """Convert a raw `.str` `"..."` literal into clean editable Unicode text."""
    inner = quoted[1:-1]
    # Remove line-continuation backslashes (`\` followed by optional spaces + CRLF/LF)
    inner = re.sub(r"\\[ \t]*\r?\n", "", inner)
    # Normalize CRLF -> LF for clean editing
    inner = inner.replace("\r\n", "\n")
    # Unescape `\"` and `\\`
    out: list[str] = []
    i = 0
    n = len(inner)
    while i < n:
        ch = inner[i]
        if ch == "\\" and i + 1 < n:
            nxt = inner[i + 1]
            if nxt == '"':
                out.append('"')
                i += 2
                continue
            elif nxt == "n":
                out.append("\n")
                i += 2
                continue
            elif nxt == "t":
                out.append("\t")
                i += 2
                continue
            elif nxt == "\\":
                out.append("\\")
                i += 2
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def format_str_literal(value: str) -> str:
    """Format clean editable text back into a valid Dark Engine `.str` quoted string."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    # Dark Engine prefers CRLF line endings
    escaped = escaped.replace("\r\n", "\n").replace("\n", "\r\n")
    return f'"{escaped}"'


def _strip_comments_for_mask(text: str) -> str:
    """Replace //, ;, and /* */ comments outside quotes with spaces of identical length so offsets match."""
    chars = list(text)
    i = 0
    n = len(chars)
    in_quote = False
    while i < n:
        c = chars[i]
        if in_quote:
            if c == "\\" and i + 1 < n:
                i += 2
                continue
            if c == '"':
                in_quote = False
            i += 1
            continue

        if c == '"':
            in_quote = True
            i += 1
            continue

        # Single-line // or \\ comment or ; comment at start of line/after whitespace
        if (c == "/" and i + 1 < n and chars[i + 1] == "/") or (
            c == "\\" and i + 1 < n and chars[i + 1] == "\\"
        ):
            while i < n and chars[i] not in ("\r", "\n"):
                chars[i] = " "
                i += 1
            continue

        if c == ";":
            while i < n and chars[i] not in ("\r", "\n"):
                chars[i] = " "
                i += 1
            continue

        if c == "/" and i + 1 < n and chars[i + 1] == "*":
            chars[i] = " "
            chars[i + 1] = " "
            i += 2
            while i < n:
                if chars[i] == "*" and i + 1 < n and chars[i + 1] == "/":
                    chars[i] = " "
                    chars[i + 1] = " "
                    i += 2
                    break
                if chars[i] not in ("\r", "\n"):
                    chars[i] = " "
                i += 1
            continue

        i += 1
    return "".join(chars)


def parse_str_bytes(raw: bytes, filename: str = "", source_hint: str = "") -> ParsedStrFile:
    """Parse a Dark Engine `.STR` file preserving exact structure, comments, and entry spans."""
    decoded, enc = decode_thief_bytes(raw, source_hint=source_hint or filename)
    masked = _strip_comments_for_mask(decoded)
    fname_lower = filename.lower().rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    file_non_translatable = fname_lower in NON_TRANSLATABLE_FILE_NAMES

    entries: list[ParsedStrEntry] = []
    for m in _STR_ENTRY_RE.finditer(masked):
        key = m.group(1)
        q_start, q_end = m.span(2)
        orig_quoted = decoded[q_start:q_end]
        val = _unescape_str_literal(orig_quoted)
        line_no = decoded.count("\n", 0, m.start()) + 1
        translatable = (
            not file_non_translatable
            and not bool(NON_TRANSLATABLE_BOOK_KEY_RE.match(key))
            and bool(val.strip())
        )
        entries.append(
            ParsedStrEntry(
                key=key,
                value=val,
                translatable=translatable,
                quote_start=q_start,
                quote_end=q_end,
                line_number=line_no,
            )
        )
    return ParsedStrFile(raw_decoded=decoded, detected_encoding=enc, entries=entries)


def rebuild_str_bytes(
    parsed: ParsedStrFile,
    translations_by_key_or_index: dict[str, str],
    target_kind: TargetKind = "book",
) -> bytes:
    """
    Losslessly rebuild a `.STR` file with updated values and encode into `Thief-MXP-ES` bytes.
    Lookup checks `f"{idx}:{entry.key}"` first, then `entry.key` (case-insensitive fallback).
    """
    lower_map = {k.lower(): v for k, v in translations_by_key_or_index.items()}
    pieces: list[str] = []
    cursor = 0
    src = parsed.raw_decoded

    for idx, entry in enumerate(parsed.entries):
        pieces.append(src[cursor : entry.quote_start])
        exact_id = f"{idx}:{entry.key}"
        new_val: str | None = None
        if exact_id in translations_by_key_or_index:
            new_val = translations_by_key_or_index[exact_id]
        elif entry.key in translations_by_key_or_index:
            new_val = translations_by_key_or_index[entry.key]
        elif entry.key.lower() in lower_map:
            new_val = lower_map[entry.key.lower()]

        if entry.translatable and new_val is not None and new_val != "":
            pieces.append(format_str_literal(new_val))
        else:
            pieces.append(src[entry.quote_start : entry.quote_end])
        cursor = entry.quote_end

    pieces.append(src[cursor:])
    rebuilt_text = "".join(pieces)
    return encode_thief_spanish(rebuilt_text, target_kind=target_kind)


# ==============================================================================
# `.SUB` (NewDark SUB1) Parser & Builder
# ==============================================================================


@dataclass
class ParsedSubLine:
    sound_id: str
    sub_index: int  # 0 for single Sub, 0..k for MultiSub
    text: str
    sub_type: str = "convo"
    descr: str = ""
    time_ms: int | None = None
    length_ms: int | None = None
    quote_start: int = 0
    quote_end: int = 0


@dataclass
class ParsedSubFile:
    raw_decoded: str
    detected_encoding: str
    lines: list[ParsedSubLine] = field(default_factory=list)


_SUB_BLOCK_TYPE_RE = re.compile(r'(?i)\bType\s+"([^"]*)"')
_SUB_BLOCK_DESCR_RE = re.compile(r'(?i)\bDescr\s+"([^"]*)"')
_SUB_SINGLE_RE = re.compile(
    r'(?is)\bSub\s+"([^"]+)"\s*\{([^{}]*)\}'
)
_SUB_MULTI_RE = re.compile(
    r'(?is)\bMultiSub\s+"([^"]+)"\s*\{((?:\s*\{[^{}]*\}\s*|//[^\r\n]*\r?\n|\s+)*)\}'
)
_SUB_TEXT_FIELD_RE = re.compile(r'(?i)\bText\s+("(?:\\.|[^"\\])*")')
_SUB_TIME_FIELD_RE = re.compile(r"(?i)\bTime\s+(\d+)")
_SUB_LEN_FIELD_RE = re.compile(r"(?i)\bLength\s+(\d+)")
_SUB_INNER_ITEM_RE = re.compile(r"\{([^{}]*)\}")


def parse_sub_bytes(raw: bytes, source_hint: str = "") -> ParsedSubFile:
    """Parse a NewDark `SUB1` `.sub` file into editable subtitle segments."""
    decoded, enc = decode_thief_bytes(raw, source_hint=source_hint)
    masked = _strip_comments_for_mask(decoded)
    lines: list[ParsedSubLine] = []

    # Track current Type/Descr before each Sub/MultiSub
    for m in _SUB_SINGLE_RE.finditer(masked):
        snd_id = decoded[m.start(1) : m.end(1)]
        body_start = m.start(2)
        body_masked = m.group(2)
        tm = _SUB_TEXT_FIELD_RE.search(body_masked)
        if not tm:
            continue
        q_start = body_start + tm.start(1)
        q_end = body_start + tm.end(1)
        val = _unescape_str_literal(decoded[q_start:q_end])
        if not val.strip():
            continue
        # Look back up to 600 chars for Type/Descr
        header_ctx = decoded[max(0, m.start() - 600) : m.start()]
        type_matches = _SUB_BLOCK_TYPE_RE.findall(header_ctx)
        descr_matches = _SUB_BLOCK_DESCR_RE.findall(header_ctx)
        time_m = _SUB_TIME_FIELD_RE.search(body_masked)
        len_m = _SUB_LEN_FIELD_RE.search(body_masked)
        lines.append(
            ParsedSubLine(
                sound_id=snd_id,
                sub_index=0,
                text=val,
                sub_type=type_matches[-1] if type_matches else "convo",
                descr=descr_matches[-1] if descr_matches else "",
                time_ms=int(time_m.group(1)) if time_m else None,
                length_ms=int(len_m.group(1)) if len_m else None,
                quote_start=q_start,
                quote_end=q_end,
            )
        )

    for m in _SUB_MULTI_RE.finditer(masked):
        snd_id = decoded[m.start(1) : m.end(1)]
        inner_base = m.start(2)
        inner_masked = m.group(2)
        header_ctx = decoded[max(0, m.start() - 600) : m.start()]
        type_matches = _SUB_BLOCK_TYPE_RE.findall(header_ctx)
        descr_matches = _SUB_BLOCK_DESCR_RE.findall(header_ctx)
        sub_type = type_matches[-1] if type_matches else "convo"
        descr = descr_matches[-1] if descr_matches else ""

        for idx, item_m in enumerate(_SUB_INNER_ITEM_RE.finditer(inner_masked)):
            item_base = inner_base + item_m.start(1)
            item_body = item_m.group(1)
            tm = _SUB_TEXT_FIELD_RE.search(item_body)
            if not tm:
                continue
            q_start = item_base + tm.start(1)
            q_end = item_base + tm.end(1)
            val = _unescape_str_literal(decoded[q_start:q_end])
            if not val.strip():
                continue
            time_m = _SUB_TIME_FIELD_RE.search(item_body)
            len_m = _SUB_LEN_FIELD_RE.search(item_body)
            lines.append(
                ParsedSubLine(
                    sound_id=snd_id,
                    sub_index=idx,
                    text=val,
                    sub_type=sub_type,
                    descr=descr,
                    time_ms=int(time_m.group(1)) if time_m else 0,
                    length_ms=int(len_m.group(1)) if len_m else 3000,
                    quote_start=q_start,
                    quote_end=q_end,
                )
            )

    lines.sort(key=lambda x: x.quote_start)
    return ParsedSubFile(raw_decoded=decoded, detected_encoding=enc, lines=lines)


def rebuild_sub_bytes(parsed: ParsedSubFile, translations: dict[str, str]) -> bytes:
    """Rebuild an existing `.sub` file replacing translated `Text "..."` literals."""
    pieces: list[str] = []
    cursor = 0
    src = parsed.raw_decoded
    for line in parsed.lines:
        pieces.append(src[cursor : line.quote_start])
        seg_key = f"{line.sound_id}#{line.sub_index}"
        new_val = translations.get(seg_key) or (
            translations.get(line.sound_id) if line.sub_index == 0 else None
        )
        if new_val:
            escaped = new_val.replace("\\", "\\\\").replace('"', '\\"').replace("\r\n", "\\n").replace("\n", "\\n")
            pieces.append(f'"{escaped}"')
        else:
            pieces.append(src[line.quote_start : line.quote_end])
        cursor = line.quote_end
    pieces.append(src[cursor:])
    return encode_thief_spanish("".join(pieces), target_kind="subtitle")


def generate_newdark_sub_bytes(generated_entries: list[dict]) -> bytes:
    """
    Build a brand-new NewDark `SUB1` `.sub` file from transcribed & translated audio/movie cues!
    Each item in `generated_entries`:
      {
        "sound_id": "gold1" or "movie/b17",
        "sub_type": "player" | "convo" | "bark" | "movie",
        "descr": "Garrett",
        "cues": [ { "time_ms": 0, "length_ms": 3500, "text": "..." }, ... ]
      }
    """
    out: list[str] = [
        "SUB1",
        "",
        "// Generado automaticamente por Thief Lore & Translation Studio (ES-AR)",
        "",
    ]
    for item in generated_entries:
        cues = [c for c in item.get("cues", []) if str(c.get("text", "")).strip()]
        if not cues:
            continue
        sub_type = item.get("sub_type", "convo")
        descr = item.get("descr", "")
        sound_id = item["sound_id"]
        out.append("{")
        out.append(f'\tType\t"{sub_type}"')
        if descr and sub_type != "movie":
            out.append(f'\tDescr\t"{descr}"')

        if len(cues) == 1 and sub_type != "movie" and cues[0].get("time_ms", 0) == 0:
            txt = str(cues[0]["text"]).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
            length_part = f' Length {int(cues[0]["length_ms"])}' if cues[0].get("length_ms") else ""
            out.append(f'\tSub "{sound_id}" {{ Text "{txt}"{length_part} }}')
        else:
            out.append(f'\tMultiSub "{sound_id}"')
            out.append("\t{")
            for c in cues:
                t_ms = int(c.get("time_ms", 0))
                l_ms = max(800, int(c.get("length_ms", 3000)))
                txt = str(c["text"]).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
                out.append(f'\t\t{{ Time {t_ms} Length {l_ms} Text "{txt}" }}')
            out.append("\t}")
        out.append("}")
        out.append("")

    joined = "\r\n".join(out)
    return encode_thief_spanish(joined, target_kind="subtitle")


# ==============================================================================
# Template Group Detection (e.g. 15274.str .. 83625.str randomized code books)
# ==============================================================================

_TEMPLATE_NUM_RE = re.compile(r"\b\d+\b")


def compute_template_signature(text: str) -> tuple[str | None, list[str]]:
    """
    If `text` contains standalone numbers, produce a normalized skeleton replacing each number
    with `{NUM_0}`, `{NUM_1}`, ... so identical randomized code notes share one template hash.
    """
    nums = _TEMPLATE_NUM_RE.findall(text)
    if not nums or len(text.strip()) < 25:
        return None, []
    idx = 0

    def _repl(_m: re.Match) -> str:
        nonlocal idx
        tok = f"{{NUM_{idx}}}"
        idx += 1
        return tok

    skeleton = _TEMPLATE_NUM_RE.sub(_repl, text.strip())
    sig = hashlib.sha1(skeleton.encode("utf-8")).hexdigest()[:12]
    return sig, nums


def apply_template_numbers(
    translated_text: str,
    donor_numbers: list[str],
    recipient_numbers: list[str],
) -> str:
    """Substitute `donor_numbers` with `recipient_numbers` when propagating across a template group."""
    if len(donor_numbers) != len(recipient_numbers) or not donor_numbers:
        return translated_text
    res = translated_text
    for d_num, r_num in zip(donor_numbers, recipient_numbers):
        if d_num != r_num:
            res = re.sub(rf"\b{re.escape(d_num)}\b", r_num, res, count=1)
    return res


# ==============================================================================
# Squirrel `.nut` HUD Text Scanner
# ==============================================================================

_NUT_TEXTMSG_RE = re.compile(
    r'DarkUI\.TextMessage\s*\(\s*("(?:\\.|[^"\\])*")'
)


def scan_squirrel_hud_strings(raw: bytes) -> list[tuple[int, str]]:
    """Return [(line_no, message_text)] for any literal `DarkUI.TextMessage("...")` in a `.nut` script."""
    decoded, _ = decode_thief_bytes(raw)
    masked = _strip_comments_for_mask(decoded)
    found: list[tuple[int, str]] = []
    for m in _NUT_TEXTMSG_RE.finditer(masked):
        q_start, q_end = m.span(1)
        val = _unescape_str_literal(decoded[q_start:q_end])
        if val.strip():
            line_no = decoded.count("\n", 0, m.start()) + 1
            found.append((line_no, val))
    return found
