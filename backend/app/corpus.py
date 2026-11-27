"""
Parallel Base-Game Corpus Indexer for Thief 1 (The Dark Project / Gold) & Thief 2 (The Metal Age).

Extracts original English strings/books/goals/subtitles from `.CRF` archives in `RES/`
and pairs them with existing Spanish translations in `C:\\MXP.dev\\MXPack-Thief`, giving us:
1. Instant 100% pre-matching for base-game items/descriptions/titles inside Fan Missions.
2. Fast FTS5 parallel search so both Gemini and the human translator can consult how any
   term, item, faction, or prayer was translated in Thief 1 & Thief 2.
"""

from __future__ import annotations

import pathlib
import re
import sqlite3
import zipfile
from typing import Any

from .db import get_conn, get_settings
from .parsers import parse_str_bytes, parse_sub_bytes


def _read_crf_str_map(crf_path: pathlib.Path) -> dict[tuple[str, str], str]:
    """Return {(normalized_file_id, entry_key_lower): english_value} from a `.crf` zip archive."""
    out: dict[tuple[str, str], str] = {}
    if not crf_path.exists():
        return out
    try:
        with zipfile.ZipFile(crf_path, "r") as zf:
            for name in zf.namelist():
                if not name.lower().endswith(".str"):
                    continue
                norm_path = name.replace("\\", "/").lower()
                # Normalize e.g. 'english/objnames.str' -> 'objnames.str',
                # 'miss1/english/goals.str' -> 'miss1/goals.str'
                parts = [p for p in norm_path.split("/") if p and p != "english"]
                file_id = "/".join(parts)
                raw = zf.read(name)
                parsed = parse_str_bytes(raw, filename=name, source_hint="english")
                for e in parsed.entries:
                    if e.translatable:
                        out[(file_id, e.key.lower())] = e.value
    except Exception:
        pass
    return out


def ensure_corpus_indexed(force: bool = False) -> dict[str, Any]:
    """Build or verify the SQLite parallel corpus index from MXPack-Thief."""
    conn = get_conn()
    try:
        existing = conn.execute("SELECT COUNT(*) FROM corpus_entries").fetchone()[0]
        if existing > 0 and not force:
            by_game = {
                r["game"]: r["cnt"]
                for r in conn.execute(
                    "SELECT game, COUNT(*) AS cnt FROM corpus_entries GROUP BY game"
                ).fetchall()
            }
            return {"indexed": existing, "by_game": by_game, "rebuilt": False}

        settings = get_settings(conn)
        mxp = pathlib.Path(settings.get("mxpack_path", r"C:\MXP.dev\MXPack-Thief"))
        t1_dir = mxp / "Thief - The Dark Project"
        t2_dir = mxp / "Thief 2 - The Metal Age"

        rows_to_insert: list[tuple[str, str, str, str, str, str]] = []

        # ======================================================================
        # 1. THIEF 2 PARALLEL CORPUS (Strings, Books, Mission Goals, Subtitles)
        # ======================================================================
        if t2_dir.exists():
            # 1a. Strings (OBJNAMES, OBJDESCS, TITLES, PLAYHINT, PLAYACT)
            en_t2_strings = _read_crf_str_map(t2_dir / "RES" / "strings.crf")
            sp_str_dir = t2_dir / "strings" / "spanish"
            if sp_str_dir.exists():
                for sp_file in sp_str_dir.glob("*.STR"):
                    fid = sp_file.name.lower()
                    parsed_es = parse_str_bytes(
                        sp_file.read_bytes(), filename=sp_file.name, source_hint="spanish"
                    )
                    for e in parsed_es.entries:
                        if not e.translatable:
                            continue
                        en_val = en_t2_strings.get((fid, e.key.lower()), "")
                        rows_to_insert.append(("T2", "strings", fid, e.key, en_val, e.value))

            # 1b. Books (500+ parallel books in RES/books.crf <-> books/spanish)
            en_t2_books = _read_crf_str_map(t2_dir / "RES" / "books.crf")
            sp_books_dir = t2_dir / "books" / "spanish"
            if sp_books_dir.exists():
                for sp_file in sp_books_dir.glob("*.STR"):
                    fid = sp_file.name.lower()
                    parsed_es = parse_str_bytes(
                        sp_file.read_bytes(), filename=sp_file.name, source_hint="spanish"
                    )
                    for e in parsed_es.entries:
                        if not e.translatable:
                            continue
                        en_val = en_t2_books.get((fid, e.key.lower()), "")
                        rows_to_insert.append(("T2", "books", fid, e.key, en_val, e.value))

            # 1c. Mission Goals (RES/intrface.crf <-> intrface/miss*/spanish/goals.str)
            en_t2_intr = _read_crf_str_map(t2_dir / "RES" / "intrface.crf")
            intr_dir = t2_dir / "intrface"
            if intr_dir.exists():
                for sp_goal in intr_dir.glob("miss*/spanish/*.str"):
                    miss_name = sp_goal.parent.parent.name.lower()
                    fid = f"{miss_name}/{sp_goal.name.lower()}"
                    parsed_es = parse_str_bytes(
                        sp_goal.read_bytes(), filename=sp_goal.name, source_hint="spanish"
                    )
                    for e in parsed_es.entries:
                        if not e.translatable:
                            continue
                        en_val = en_t2_intr.get((fid, e.key.lower()), "")
                        rows_to_insert.append(("T2", "goals", fid, e.key, en_val, e.value))

            # 1d. T2 Spanish Subtitles (Garrett, guards, Karras, Mechanists, Pagans)
            sp_sub_dir = t2_dir / "subtitles" / "spanish"
            if sp_sub_dir.exists():
                for sub_file in list(sp_sub_dir.glob("*.sub"))[:25]:
                    parsed_sub = parse_sub_bytes(sub_file.read_bytes(), source_hint="spanish")
                    for line in parsed_sub.lines:
                        rows_to_insert.append(
                            (
                                "T2",
                                "subtitles",
                                sub_file.name.lower(),
                                line.sound_id,
                                "",
                                line.text,
                            )
                        )

        # ======================================================================
        # 2. THIEF 1 / GOLD PARALLEL CORPUS (Books, Strings, Subtitles EN<->ES)
        # ======================================================================
        if t1_dir.exists():
            # 2a. Books: RES/books.crf + tgpatch/books.crf (EN) <-> books/english/*.STR (ES in MXP)
            en_t1_books = _read_crf_str_map(t1_dir / "RES" / "books.crf")
            en_t1_books.update(_read_crf_str_map(t1_dir / "tgpatch" / "books.crf"))
            t1_books_on_disk = t1_dir / "books" / "english"
            if t1_books_on_disk.exists():
                for sp_file in t1_books_on_disk.glob("*.STR"):
                    raw = sp_file.read_bytes()
                    parsed_es = parse_str_bytes(raw, filename=sp_file.name)
                    if parsed_es.detected_encoding != "thief-mxp-es":
                        continue
                    fid = sp_file.name.lower()
                    for e in parsed_es.entries:
                        if not e.translatable:
                            continue
                        en_val = en_t1_books.get((fid, e.key.lower()), "")
                        rows_to_insert.append(("T1", "books", fid, e.key, en_val, e.value))

            # 2b. T1 Strings: RES/strings.crf + tgpatch/Strings.crf (EN) <-> patches/INTRFACE.CRF or strings
            en_t1_strings = _read_crf_str_map(t1_dir / "RES" / "strings.crf")
            en_t1_strings.update(_read_crf_str_map(t1_dir / "tgpatch" / "Strings.crf"))
            sp_t1_intr = _read_crf_str_map_spanish(t1_dir / "patches" / "INTRFACE.CRF")
            for (fid, key_low), es_val in sp_t1_intr.items():
                en_val = en_t1_strings.get((fid, key_low), "")
                rows_to_insert.append(("T1", "strings", fid, key_low, en_val, es_val))

            # 2c. T1 Subtitles: subtitles/english/*.sub <-> subtitles/spanish/*.sub (exact sound_id!)
            en_sub_map: dict[str, str] = {}
            t1_sub_en = t1_dir / "subtitles" / "english"
            t1_sub_es = t1_dir / "subtitles" / "spanish"
            if t1_sub_en.exists():
                for sf in t1_sub_en.glob("*.sub"):
                    ps = parse_sub_bytes(sf.read_bytes(), source_hint="english")
                    for ln in ps.lines:
                        en_sub_map[f"{ln.sound_id.lower()}#{ln.sub_index}"] = ln.text
            if t1_sub_es.exists():
                for sf in t1_sub_es.glob("*.sub"):
                    ps = parse_sub_bytes(sf.read_bytes(), source_hint="spanish")
                    for ln in ps.lines:
                        en_val = en_sub_map.get(f"{ln.sound_id.lower()}#{ln.sub_index}", "")
                        rows_to_insert.append(
                            ("T1", "subtitles", sf.name.lower(), ln.sound_id, en_val, ln.text)
                        )

        conn.execute("DELETE FROM corpus_entries;")
        conn.execute("DELETE FROM corpus_fts;")
        conn.executemany(
            """
            INSERT INTO corpus_entries(game, category, file_key, entry_key, text_en, text_es)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            rows_to_insert,
        )
        conn.execute("INSERT INTO corpus_fts(corpus_fts) VALUES('rebuild');")
        conn.commit()

        by_game = {
            r["game"]: r["cnt"]
            for r in conn.execute(
                "SELECT game, COUNT(*) AS cnt FROM corpus_entries GROUP BY game"
            ).fetchall()
        }
        return {"indexed": len(rows_to_insert), "by_game": by_game, "rebuilt": True}
    finally:
        conn.close()


def _read_crf_str_map_spanish(crf_path: pathlib.Path) -> dict[tuple[str, str], str]:
    out: dict[tuple[str, str], str] = {}
    if not crf_path.exists():
        return out
    try:
        with zipfile.ZipFile(crf_path, "r") as zf:
            for name in zf.namelist():
                if not name.lower().endswith(".str"):
                    continue
                norm_path = name.replace("\\", "/").lower()
                parts = [p for p in norm_path.split("/") if p and p not in ("english", "spanish")]
                file_id = "/".join(parts)
                parsed = parse_str_bytes(zf.read(name), filename=name, source_hint="spanish")
                for e in parsed.entries:
                    if e.translatable:
                        out[(file_id, e.key.lower())] = e.value
    except Exception:
        pass
    return out


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip()).lower()


def build_exact_base_lookup(conn: sqlite3.Connection) -> dict[tuple[str, str], tuple[str, str]]:
    """
    Return {(file_stem_lower, entry_key_lower): (norm_en, text_es)} for base-game `strings`
    (`objnames.str`, `objdescs.str`, `titles.str`) so standard Thief 1/2 entries in FMs match instantly.
    """
    rows = conn.execute(
        """
        SELECT file_key, entry_key, text_en, text_es
        FROM corpus_entries
        WHERE category = 'strings' AND text_es != ''
        """
    ).fetchall()
    lookup: dict[tuple[str, str], tuple[str, str]] = {}
    for r in rows:
        fkey = r["file_key"].rsplit("/", 1)[-1].lower()
        ekey = r["entry_key"].lower()
        lookup[(fkey, ekey)] = (_norm_ws(r["text_en"]), r["text_es"])
    return lookup


def search_corpus(query: str, game: str = "", category: str = "", limit: int = 30) -> list[dict]:
    """Search parallel English <-> Spanish Thief 1 & 2 corpus via FTS5 or LIKE fallback."""
    conn = get_conn()
    try:
        q = query.strip()
        if not q:
            sql = "SELECT id, game, category, file_key, entry_key, text_en, text_es FROM corpus_entries WHERE 1=1"
            params: list[Any] = []
            if game:
                sql += " AND game = ?"
                params.append(game)
            if category:
                sql += " AND category = ?"
                params.append(category)
            sql += " AND text_en != '' LIMIT ?"
            params.append(limit)
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

        # Clean FTS query tokens
        tokens = re.findall(r"[\wáéíóúñüÁÉÍÓÚÑÜ]+", q)
        if tokens:
            fts_q = " AND ".join(f'"{t}"*' for t in tokens[:6])
            sql = """
                SELECT c.id, c.game, c.category, c.file_key, c.entry_key, c.text_en, c.text_es
                FROM corpus_fts f
                JOIN corpus_entries c ON c.id = f.rowid
                WHERE corpus_fts MATCH ?
            """
            params = [fts_q]
            if game:
                sql += " AND c.game = ?"
                params.append(game)
            if category:
                sql += " AND c.category = ?"
                params.append(category)
            sql += " LIMIT ?"
            params.append(limit)
            try:
                rows = conn.execute(sql, params).fetchall()
                if rows:
                    return [dict(r) for r in rows]
            except sqlite3.OperationalError:
                pass

        # Fallback substring search
        like = f"%{q}%"
        sql = """
            SELECT id, game, category, file_key, entry_key, text_en, text_es
            FROM corpus_entries
            WHERE (text_en LIKE ? OR text_es LIKE ? OR entry_key LIKE ?)
        """
        params = [like, like, like]
        if game:
            sql += " AND game = ?"
            params.append(game)
        if category:
            sql += " AND category = ?"
            params.append(category)
        sql += " LIMIT ?"
        params.append(limit)
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()
