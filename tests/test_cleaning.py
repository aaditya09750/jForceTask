"""Tests for date parsing, aliases, unknown tokens, and schema checks."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from delivery_sla.cleaning import clean_and_flag
from delivery_sla.ingestion import load_raw_csv
from delivery_sla.models import PipelineConfig
from tests.conftest import make_row, write_csv


def test_dd_mm_yy_parsing(tmp_path: Path) -> None:
    csv_path = write_csv(
        tmp_path / "dates.csv",
        [make_row(order_date="29-04-26", shipped_at="01-05-26", delivered_at="01-06-26")],
    )
    raw_df, _, _ = load_raw_csv(csv_path)
    cleaned = clean_and_flag(raw_df, PipelineConfig())

    assert cleaned.loc[0, "order_date"] == pd.Timestamp("2026-04-29")
    assert cleaned.loc[0, "shipped_at"] == pd.Timestamp("2026-05-01")
    # 01-06-26 is June 1, not Jan 6.
    assert cleaned.loc[0, "delivered_at"] == pd.Timestamp("2026-06-01")


def test_bad_date_gets_flagged(tmp_path: Path) -> None:
    csv_path = write_csv(tmp_path / "bad_date.csv", [make_row(delivered_at="2026/05/04")])
    raw_df, _, _ = load_raw_csv(csv_path)
    cleaned = clean_and_flag(raw_df, PipelineConfig())

    assert pd.isna(cleaned.loc[0, "delivered_at"])
    assert "invalid_delivered_at_date" in cleaned.loc[0, "dq_flags"]


def test_aliases_normalized_and_unknown_kept(tmp_path: Path) -> None:
    csv_path = write_csv(
        tmp_path / "aliases.csv",
        [
            make_row(order_id="A1", courier="shipquick", city="Bangalore"),
            make_row(order_id="A2", courier="Bluedart", city="mumbai"),
            make_row(order_id="A3", courier="MysteryExpress", city="Pune"),
        ],
    )
    raw_df, _, _ = load_raw_csv(csv_path)
    cleaned = clean_and_flag(raw_df, PipelineConfig()).set_index("order_id")

    assert cleaned.loc["A1", "courier"] == "ShipQuick"
    assert cleaned.loc["A1", "city"] == "Bengaluru"
    assert "courier_case_normalized" in cleaned.loc["A1", "dq_flags"]
    assert "city_alias_normalized" in cleaned.loc["A1", "dq_flags"]

    assert cleaned.loc["A2", "courier"] == "Blue Dart"
    assert "courier_alias_normalized" in cleaned.loc["A2", "dq_flags"]

    # Unknown courier stays untouched so the pipeline quarantines it.
    assert cleaned.loc["A3", "courier"] == "MysteryExpress"
    assert bool(cleaned.loc["A3", "courier_known"]) is False
    assert "unknown_courier" in cleaned.loc["A3", "dq_flags"]


def test_bad_promised_days_flagged(tmp_path: Path) -> None:
    csv_path = write_csv(
        tmp_path / "sla.csv",
        [
            make_row(order_id="S1", promised_days="-2"),
            make_row(order_id="S2", promised_days="0"),
            make_row(order_id="S3", promised_days="2.5"),
            make_row(order_id="S4", promised_days="inf"),
        ],
    )
    raw_df, _, _ = load_raw_csv(csv_path)
    cleaned = clean_and_flag(raw_df, PipelineConfig()).set_index("order_id")

    assert pd.isna(cleaned.loc["S1", "promised_days"])
    assert "negative_promised_days" in cleaned.loc["S1", "dq_flags"]
    assert pd.isna(cleaned.loc["S2", "promised_days"])
    assert "zero_promised_days" in cleaned.loc["S2", "dq_flags"]
    assert pd.isna(cleaned.loc["S3", "promised_days"])
    assert "invalid_promised_days_non_integer" in cleaned.loc["S3", "dq_flags"]
    assert pd.isna(cleaned.loc["S4", "promised_days"])
    assert "invalid_promised_days_non_integer" in cleaned.loc["S4", "dq_flags"]


def test_extra_columns_flagged_and_missing_raises(tmp_path: Path) -> None:
    extra_csv = write_csv(tmp_path / "extra.csv", [make_row()])
    _, report, _ = load_raw_csv(extra_csv)
    assert report.has_drift is True
    assert set(report.undocumented_columns) == {"customer_id", "order_value"}

    bad_csv = write_csv(
        tmp_path / "missing.csv",
        [make_row()],
        headers=["order_id", "courier", "delivered_at"],
    )
    with pytest.raises(ValueError, match="missing required column"):
        load_raw_csv(bad_csv)
