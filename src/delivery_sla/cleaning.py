"""Vectorized parsing, alias cleanup, and data-quality flags."""

from __future__ import annotations

import numpy as np
import pandas as pd

from delivery_sla.config import (
    BOOL_TOKEN_MAP,
    CITY_ALIASES,
    COURIER_ALIASES,
    DATE_COLUMNS,
    ORDER_STATUS_MAP,
    ORDER_STATUS_RANK,
    PAYMENT_STATUS_MAP,
    PAYMENT_STATUS_RANK,
)
from delivery_sla.models import PipelineConfig


def _clean_text(series: pd.Series) -> pd.Series:
    """Trim whitespace and collapse repeated spaces."""
    return series.astype(str).str.strip().str.replace(r"\s+", " ", regex=True)


def _join_flags(flag_masks: list[tuple[str, pd.Series]], index: pd.Index) -> list[tuple[str, ...]]:
    """Combine boolean mask series into a deduplicated tuple of flag names per row."""
    active = [(name, mask.fillna(False).to_numpy(dtype=bool)) for name, mask in flag_masks]
    n_rows = len(index)
    return [tuple(name for name, arr in active if arr[i]) for i in range(n_rows)]


def clean_and_flag(raw_df: pd.DataFrame, config: PipelineConfig) -> pd.DataFrame:
    """Parse raw string columns into typed fields without silently fixing bad values."""
    df = pd.DataFrame(index=raw_df.index)
    df["_raw_row_id"] = raw_df["_raw_row_id"].astype(int)
    df["order_id"] = _clean_text(raw_df["order_id"])
    df["customer_id"] = (
        _clean_text(raw_df["customer_id"]) if "customer_id" in raw_df.columns else ""
    )

    flag_masks: list[tuple[str, pd.Series]] = [("missing_order_id", df["order_id"] == "")]

    # Strict date parsing stops DD-MM-YY values from flipping to MM-DD-YY.
    for col in DATE_COLUMNS:
        tokens = _clean_text(raw_df[col])
        parsed = pd.to_datetime(
            tokens.where(tokens != "", pd.NA),
            format=config.date_format,
            errors="coerce",
        )
        df[col] = parsed
        flag_masks.append((f"invalid_{col}_date", (tokens != "") & parsed.isna()))
        if col in ("delivered_at", "updated_at"):
            df[f"raw_{col}"] = tokens

    # Entities: unknown names stay intact and get flagged for quarantine.
    for col, alias_map in (("courier", COURIER_ALIASES), ("city", CITY_ALIASES)):
        raw_tok = _clean_text(raw_df[col])
        mapped = raw_tok.str.lower().map(alias_map)
        known = mapped.notna()
        df[col] = mapped.where(known, raw_tok.where(raw_tok != "", None))
        df[f"{col}_known"] = known
        df[f"raw_{col}"] = raw_tok

        changed = known & (raw_tok != mapped)
        case_only = changed & (raw_tok.str.lower() == mapped.str.lower())
        flag_masks.extend(
            [
                (f"missing_{col}", raw_tok == ""),
                (f"unknown_{col}", (raw_tok != "") & ~known),
                (f"{col}_case_normalized", case_only),
                (f"{col}_alias_normalized", changed & ~case_only),
            ]
        )

    # Closed-set enums
    for col, token_map in (
        ("payment_status", PAYMENT_STATUS_MAP),
        ("order_status", ORDER_STATUS_MAP),
    ):
        raw_tok = _clean_text(raw_df[col])
        mapped = raw_tok.str.lower().map(token_map)
        df[col] = mapped.where(mapped.notna(), None)
        df[f"raw_{col}"] = raw_tok
        flag_masks.extend(
            [
                (f"missing_{col}", raw_tok == ""),
                (f"unknown_{col}", (raw_tok != "") & mapped.isna()),
                (f"{col}_case_normalized", mapped.notna() & (raw_tok != mapped)),
            ]
        )

    test_tok = _clean_text(raw_df["is_test_order"])
    test_mapped = test_tok.str.lower().map(BOOL_TOKEN_MAP)
    df["is_test_order"] = test_mapped.where(test_mapped.notna(), None)
    flag_masks.extend(
        [
            ("missing_is_test_order", test_tok == ""),
            ("unknown_is_test_order", (test_tok != "") & test_mapped.isna()),
        ]
    )

    # promised_days must be a positive finite integer.
    p_tok = _clean_text(raw_df["promised_days"])
    p_num = pd.to_numeric(p_tok.where(p_tok != "", np.nan), errors="coerce")
    is_finite = np.isfinite(p_num.to_numpy(dtype=float))
    is_whole = pd.Series(is_finite, index=df.index) & ((p_num % 1) == 0)

    raw_int = p_num.where(is_whole, np.nan).astype("Int64")
    neg_mask = raw_int.notna() & (raw_int < 0)
    zero_mask = raw_int.notna() & (raw_int == 0)

    effective = raw_int.where(raw_int > 0, pd.NA).astype("Int64")
    if config.coerce_negative_promised_days:
        effective = raw_int.abs().where(raw_int != 0, pd.NA).astype("Int64")

    df["promised_days_raw"] = raw_int
    df["promised_days"] = effective
    df["raw_promised_days"] = p_tok
    flag_masks.extend(
        [
            ("missing_promised_days", p_tok == ""),
            ("invalid_promised_days_non_numeric", (p_tok != "") & p_num.isna()),
            ("invalid_promised_days_non_integer", (p_tok != "") & p_num.notna() & ~is_whole),
            ("negative_promised_days", neg_mask),
            ("zero_promised_days", zero_mask),
        ]
    )
    if config.coerce_negative_promised_days:
        flag_masks.append(("reference_abs_sla_coerced", neg_mask))

    if "order_value" in raw_df.columns:
        val_tok = _clean_text(raw_df["order_value"])
        val_num = pd.to_numeric(val_tok.where(val_tok != "", np.nan), errors="coerce")
        df["order_value"] = val_num.where(np.isfinite(val_num.to_numpy(dtype=float)), np.nan)
    else:
        df["order_value"] = np.nan

    df["status_rank"] = df["order_status"].map(ORDER_STATUS_RANK).fillna(-1).astype(int)
    df["payment_rank"] = df["payment_status"].map(PAYMENT_STATUS_RANK).fillna(-1).astype(int)
    df["dq_flags"] = _join_flags(flag_masks, df.index)

    return df.reset_index(drop=True)
