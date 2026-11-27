"""
Persistent Error & Diagnostics Logger (`data/errors.log`) for Keeper's Desk.
Every API error, Gemini exception, or export issue is recorded with timestamp,
context, and full traceback so it can be inspected immediately from disk or UI.
"""

from __future__ import annotations

import json
import pathlib
import traceback
from datetime import datetime, timezone
from typing import Any

from .db import DATA_DIR

ERROR_LOG_PATH = DATA_DIR / "errors.log"
MAX_LOG_BYTES = 2 * 1024 * 1024  # 2 MB cap


def log_error(context: str, exc: BaseException | str, extra: dict[str, Any] | None = None) -> None:
    """Append a structured, human-readable error block to `data/errors.log`."""
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        # Rotate if huge
        if ERROR_LOG_PATH.exists() and ERROR_LOG_PATH.stat().st_size > MAX_LOG_BYTES:
            prev = ERROR_LOG_PATH.read_text(encoding="utf-8", errors="replace")
            ERROR_LOG_PATH.write_text(prev[-500_000:], encoding="utf-8")

        ts = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        tb = ""
        if isinstance(exc, BaseException):
            err_type = type(exc).__name__
            err_msg = str(exc)
            tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        else:
            err_type = "Error"
            err_msg = str(exc)

        lines = [
            "=" * 78,
            f"[{ts}] CONTEXT: {context}",
            f"ERROR: {err_type}: {err_msg}",
        ]
        if extra:
            lines.append(f"EXTRA: {json.dumps(extra, ensure_ascii=False)}")
        if tb:
            lines.append(tb.rstrip())
        lines.append("")

        with ERROR_LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    except Exception:
        pass


def read_error_log(tail_chars: int = 24000) -> str:
    if not ERROR_LOG_PATH.exists():
        return ""
    txt = ERROR_LOG_PATH.read_text(encoding="utf-8", errors="replace")
    return txt[-tail_chars:] if len(txt) > tail_chars else txt


def clear_error_log() -> None:
    if ERROR_LOG_PATH.exists():
        ERROR_LOG_PATH.write_text("", encoding="utf-8")
