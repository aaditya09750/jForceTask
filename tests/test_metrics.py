"""Tests for Wilson intervals, zero-order NaN handling, sensitivity, and shuffling."""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd
import pytest

from delivery_sla.config import SCENARIO_ABS_REF, SCENARIO_INCLUDE_PENDING, SCENARIO_PAID_ONLY
from delivery_sla.metrics import build_courier_summary, wilson_ci
from delivery_sla.models import PipelineConfig
from delivery_sla.pipeline import run_pipeline
from tests.conftest import make_row, write_csv


def test_wilson_ci_bounds() -> None:
    lo_zero, hi_zero = wilson_ci(0, 0)
    assert math.isnan(lo_zero) and math.isnan(hi_zero)

    lo_one, hi_one = wilson_ci(1, 1)
    assert 0.0 < lo_one < 0.30
    assert hi_one == pytest.approx(1.0, abs=1e-6)

    lo_small, hi_small = wilson_ci(1, 2)
    lo_large, hi_large = wilson_ci(50, 100)
    assert (hi_small - lo_small) > (hi_large - lo_large)

    with pytest.raises(ValueError, match="Invalid binomial counts"):
        wilson_ci(3, 2)


def test_zero_eligible_returns_nan_directly() -> None:
    empty_eligible = pd.DataFrame(columns=["order_id", "courier", "is_on_time"])
    summary = build_courier_summary(empty_eligible, target_couriers=["FastBee"])
    assert int(summary.loc[0, "eligible_orders"]) == 0
    assert int(summary.loc[0, "on_time_orders"]) == 0
    assert pd.isna(summary.loc[0, "on_time_rate"])


def test_paid_only_leaves_fastbee_as_nan(project_raw_csv: Path) -> None:
    result = run_pipeline(project_raw_csv, PipelineConfig(include_pending_payment=False))

    assert len(result.eligible_df) == 3
    fastbee = result.summary_df[result.summary_df["courier"] == "FastBee"].iloc[0]
    assert int(fastbee["eligible_orders"]) == 0
    assert int(fastbee["on_time_orders"]) == 0
    assert pd.isna(fastbee["on_time_rate"])


def test_sensitivity_scenarios(project_raw_csv: Path) -> None:
    result = run_pipeline(project_raw_csv, PipelineConfig(include_pending_payment=True))
    sens = result.sensitivity_df

    assert set(sens["scenario_id"]) == {
        SCENARIO_INCLUDE_PENDING,
        SCENARIO_PAID_ONLY,
        SCENARIO_ABS_REF,
    }
    ref_fastbee = sens[
        (sens["scenario_id"] == SCENARIO_ABS_REF) & (sens["courier"] == "FastBee")
    ].iloc[0]
    assert ref_fastbee["role"] == "reference_only"
    assert int(ref_fastbee["eligible_orders"]) == 2
    assert float(ref_fastbee["on_time_rate"]) == 1.0


def test_shuffled_input_gives_same_output(project_raw_csv: Path, tmp_path: Path) -> None:
    raw = pd.read_csv(project_raw_csv, dtype=str, keep_default_na=False)
    shuffled_path = tmp_path / "shuffled.csv"
    raw.sample(frac=1.0, random_state=42).to_csv(shuffled_path, index=False)

    orig_res = run_pipeline(project_raw_csv)
    shuf_res = run_pipeline(shuffled_path)

    pd.testing.assert_frame_equal(orig_res.summary_df, shuf_res.summary_df)
    pd.testing.assert_frame_equal(orig_res.reconciliation_df, shuf_res.reconciliation_df)


def test_empty_target_month(tmp_path: Path) -> None:
    csv_path = write_csv(tmp_path / "apr.csv", [make_row(delivered_at="20-04-26")])
    result = run_pipeline(csv_path, PipelineConfig(target_month="2026-05"))

    assert result.eligible_df.empty
    assert result.summary_df.empty
    assert result.enriched_df.empty
