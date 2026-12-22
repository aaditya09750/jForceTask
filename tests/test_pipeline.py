"""Tests for dedup, eligibility filters, audit output, and SLA rules."""

from __future__ import annotations

from pathlib import Path

from delivery_sla.models import PipelineConfig
from delivery_sla.pipeline import run_pipeline
from tests.conftest import make_row, write_csv


def test_may_2026_raw_csv_results(project_raw_csv: Path) -> None:
    result = run_pipeline(project_raw_csv, PipelineConfig(include_pending_payment=True))

    assert len(result.raw_df) == 10
    assert len(result.eligible_df) == 4
    assert len(result.audit_log_df) == 10
    assert set(result.eligible_df["order_id"]) == {"O1001", "O1002", "O1003", "O1006"}

    assert list(result.summary_df.columns) == [
        "courier",
        "eligible_orders",
        "on_time_orders",
        "on_time_rate",
    ]
    by_courier = result.summary_df.set_index("courier").to_dict(orient="index")
    assert by_courier["ShipQuick"] == {
        "eligible_orders": 2,
        "on_time_orders": 1,
        "on_time_rate": 0.5,
    }
    assert by_courier["Blue Dart"] == {
        "eligible_orders": 1,
        "on_time_orders": 1,
        "on_time_rate": 1.0,
    }
    assert by_courier["FastBee"] == {
        "eligible_orders": 1,
        "on_time_orders": 1,
        "on_time_rate": 1.0,
    }

    # Check exact fate of every order in audit_log.csv, including delivery_status labels.
    audit = result.audit_log_df.set_index("raw_row_id")
    assert audit.loc[1, "disposition"] == "eligible"
    assert audit.loc[1, "delivery_status"] == "On Time"
    assert int(audit.loc[1, "actual_transit_days"]) == 2
    assert audit.loc[2, "disposition"] == "excluded_superseded_snapshot"
    assert audit.loc[3, "disposition"] == "eligible"
    assert audit.loc[3, "delivery_status"] == "Late"
    assert int(audit.loc[3, "actual_transit_days"]) == 4
    assert audit.loc[4, "disposition"] == "eligible"
    assert audit.loc[5, "disposition"] == "excluded_outside_month"
    assert audit.loc[6, "disposition"] == "excluded_not_delivered"
    assert audit.loc[7, "disposition"] == "eligible"
    assert audit.loc[8, "disposition"] == "excluded_exact_duplicate"
    assert audit.loc[9, "disposition"] == "excluded_test_order"
    assert audit.loc[10, "disposition"] == "quarantined_invalid_sla"

    alert_types = dict(
        zip(result.alerts_df["order_id"], result.alerts_df["alert_type"], strict=True)
    )
    assert alert_types == {
        "O1004": "cross_month_late_delivery",
        "O1008": "invalid_promised_days",
    }


def test_latest_updated_at_wins_regardless_of_order(tmp_path: Path) -> None:
    newer = make_row(
        order_id="DUP1",
        updated_at="08-05-26",
        payment_status="Paid",
        order_status="Delivered",
        courier="ShipQuick",
    )
    older = make_row(
        order_id="DUP1",
        updated_at="07-05-26",
        payment_status="pending",
        order_status="delivered",
        courier="shipquick",
    )
    csv_path = write_csv(tmp_path / "dups.csv", [newer, older])
    result = run_pipeline(csv_path, PipelineConfig())

    assert len(result.eligible_df) == 1
    assert result.eligible_df.loc[0, "payment_status"] == "Paid"
    assert result.eligible_df.loc[0, "courier"] == "ShipQuick"
    assert (result.audit_log_df["disposition"] == "excluded_superseded_snapshot").sum() == 1


def test_same_updated_at_tie_break_is_stable(tmp_path: Path) -> None:
    row_pending = make_row(
        order_id="TIE1",
        updated_at="08-05-26",
        payment_status="Pending",
        order_status="Pending",
    )
    row_paid = make_row(
        order_id="TIE1",
        updated_at="08-05-26",
        payment_status="Paid",
        order_status="Delivered",
    )
    r1 = run_pipeline(write_csv(tmp_path / "a.csv", [row_pending, row_paid]))
    r2 = run_pipeline(write_csv(tmp_path / "b.csv", [row_paid, row_pending]))

    assert len(r1.eligible_df) == len(r2.eligible_df) == 1
    assert (
        r1.eligible_df.loc[0, "order_status"]
        == r2.eligible_df.loc[0, "order_status"]
        == "Delivered"
    )


def test_boundary_and_bad_dates_or_courier(tmp_path: Path) -> None:
    rows = [
        # 2 <= 2 counts as On Time.
        make_row(
            order_id="B1",
            order_date="01-05-26",
            shipped_at="02-05-26",
            delivered_at="04-05-26",
            promised_days="2",
        ),
        # Delivered before shipped.
        make_row(
            order_id="B2",
            order_date="05-05-26",
            shipped_at="08-05-26",
            delivered_at="06-05-26",
            promised_days="2",
        ),
        # Shipped before ordered.
        make_row(
            order_id="B3",
            order_date="08-05-26",
            shipped_at="06-05-26",
            delivered_at="09-05-26",
            promised_days="3",
        ),
        # Unknown courier.
        make_row(order_id="B4", courier="UnlistedCarrier"),
    ]
    result = run_pipeline(write_csv(tmp_path / "gates.csv", rows))

    assert list(result.eligible_df["order_id"]) == ["B1"]
    assert bool(result.eligible_df.loc[0, "is_on_time"]) is True
    disps = result.audit_log_df.set_index("order_id")["disposition"].to_dict()
    assert disps["B2"] == "quarantined_invalid_dates"
    assert disps["B3"] == "quarantined_invalid_dates"
    assert disps["B4"] == "quarantined_unknown_category"


def test_june_filter_picks_up_o1004(project_raw_csv: Path) -> None:
    result = run_pipeline(project_raw_csv, PipelineConfig(target_month="2026-06"))

    assert list(result.eligible_df["order_id"]) == ["O1004"]
    assert int(result.eligible_df.loc[0, "actual_transit_days"]) == 26
    assert bool(result.eligible_df.loc[0, "is_on_time"]) is False
    assert float(result.summary_df.loc[0, "on_time_rate"]) == 0.0
