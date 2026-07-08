"""
Utilities for reading messy CSV files that may contain metadata headers
(e.g. Pinterest Analytics exports, Google Analytics exports, etc.).

The key function `smart_read_csv` auto-detects where the actual tabular data
starts by looking for the first line that "looks like a proper CSV header".

Header row detection results are cached by (file_path, mtime) to avoid
re-scanning the file on every single request.
"""

import csv
import io
import os
from typing import Tuple, Dict
import pandas as pd


# ── Header detection cache ────────────────────────────────────────────────
# Keyed by (file_path, mtime_int). Avoids re-scanning on every request.
_header_cache: Dict[Tuple[str, int], int] = {}


def _get_mtime(file_path: str) -> int:
    try:
        return int(os.path.getmtime(file_path))
    except OSError:
        return 0


def _detect_header_row(file_path: str, max_scan: int = 50) -> int:
    """
    Scan the first `max_scan` lines of a file and return the 0-based line
    index that is most likely the real CSV header.

    Results are cached by (file_path, mtime) to avoid re-scanning.

    Strategy:
      For each candidate header line, count the *immediately consecutive*
      data rows that follow it (before any field-count break).  Real headers
      are followed by a long run of same-width rows containing numeric data.
      Metadata key-value blocks ("Content types,All") have short runs or
      no numeric rows.
    """
    cache_key = (file_path, _get_mtime(file_path))
    if cache_key in _header_cache:
        return _header_cache[cache_key]

    try:
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            lines = []
            for i, line in enumerate(f):
                lines.append(line)
                if i >= max_scan:
                    break
    except Exception:
        return 0

    if not lines:
        return 0

    best_idx = 0
    best_score = -1

    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue

        reader = csv.reader(io.StringIO(stripped))
        try:
            fields = next(reader)
        except StopIteration:
            continue

        if len(fields) < 2:
            continue

        non_empty_fields = [f.strip() for f in fields if f.strip()]
        if len(non_empty_fields) < 2:
            continue

        # A header should have mostly text (non-numeric) labels that aren't too long
        non_numeric_count = sum(1 for f in non_empty_fields if not _is_numeric(f) and len(f) < 60)
        looks_like_header = (non_numeric_count / len(non_empty_fields)) >= 0.7

        if not looks_like_header:
            continue

        n_fields = len(fields)
        consecutive = 0
        numeric_rows = 0

        for next_line in lines[idx + 1:]:
            next_stripped = next_line.strip()
            if not next_stripped:
                break
            next_reader = csv.reader(io.StringIO(next_stripped))
            try:
                next_fields = next(next_reader)
            except StopIteration:
                break
            if len(next_fields) != n_fields:
                break
            consecutive += 1
            if any(_is_numeric(f.strip()) for f in next_fields if f.strip()):
                numeric_rows += 1

        score = numeric_rows * 10000 + consecutive * 100 + idx
        if score > best_score:
            best_score = score
            best_idx = idx

    _header_cache[cache_key] = best_idx
    return best_idx


def _is_numeric(s: str) -> bool:
    """Check if a string looks like a number, including common currency and percentage formats."""
    cleaned = s.replace(",", "").replace("%", "").strip()
    for char in ["$", "€", "£", "¥"]:
        cleaned = cleaned.replace(char, "")
    try:
        float(cleaned)
        return True
    except ValueError:
        return False


def smart_read_csv(file_path: str, **kwargs) -> pd.DataFrame:
    """
    Read a CSV that may have metadata lines before the real header.

    Always runs header-row detection first.  For clean CSVs (header on row 0)
    the detection returns 0 instantly, so there is negligible overhead.

    Any extra **kwargs are forwarded to `pd.read_csv()`.
    """
    skip = _detect_header_row(file_path)
    try:
        return pd.read_csv(file_path, skiprows=skip, **kwargs)
    except Exception:
        # Last resort: try with python engine which is more forgiving
        return pd.read_csv(
            file_path, skiprows=skip, engine="python", on_bad_lines="skip", **kwargs
        )
