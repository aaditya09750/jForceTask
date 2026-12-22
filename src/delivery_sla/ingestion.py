"""Load raw CSV as strings and check headers against the prompt schema."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd

from delivery_sla.config import EXPECTED_COLUMNS
from delivery_sla.models import SchemaReport


def load_raw_csv(path: Path) -> tuple[pd.DataFrame, SchemaReport, str]:
    """Read path strictly as strings, hash it, and flag missing or extra columns."""
    resolved = path.resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"Input CSV not found: {resolved}")

    file_hash = hashlib.sha256(resolved.read_bytes()).hexdigest()

    try:
        raw_df = pd.read_csv(resolved, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    except pd.errors.EmptyDataError as exc:
        raise ValueError(f"Input CSV is empty: {resolved}") from exc

    original_headers = tuple(str(col) for col in raw_df.columns)
    trimmed_headers = tuple(col.strip() for col in original_headers)
    whitespace_diffs = tuple(
        orig for orig, clean in zip(original_headers, trimmed_headers, strict=True) if orig != clean
    )

    dup_mask = pd.Index(trimmed_headers).duplicated(keep="first")
    duplicates = tuple(
        dict.fromkeys(col for col, is_dup in zip(trimmed_headers, dup_mask, strict=True) if is_dup)
    )
    if duplicates:
        raise ValueError(f"Duplicate column headers detected after trimming: {list(duplicates)}")

    raw_df = raw_df.copy()
    raw_df.columns = list(trimmed_headers)

    expected_set = set(EXPECTED_COLUMNS)
    actual_set = set(trimmed_headers)
    missing = tuple(col for col in EXPECTED_COLUMNS if col not in actual_set)
    undocumented = tuple(col for col in trimmed_headers if col not in expected_set)

    report = SchemaReport(
        raw_columns=trimmed_headers,
        missing_columns=missing,
        undocumented_columns=undocumented,
        duplicate_columns=duplicates,
        trimmed_header_columns=whitespace_diffs,
    )

    if missing:
        raise ValueError(f"Input CSV is missing required column(s): {list(missing)}")
    if raw_df.empty:
        raise ValueError(f"Input CSV contains headers only (0 data rows): {resolved}")

    raw_df = raw_df.assign(_raw_row_id=range(1, len(raw_df) + 1))
    return raw_df, report, file_hash
