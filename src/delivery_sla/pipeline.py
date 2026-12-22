"""Deduplication, eligibility filtering, audit trail, alerts, and SLA math."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pandas as pd

from delivery_sla.cleaning import clean_and_flag
from delivery_sla.config import (
    DEDUP_COMPARE_COLUMNS,
    SCENARIO_ABS_REF,
    SCENARIO_INCLUDE_PENDING,
    SCENARIO_PAID_ONLY,
)
from delivery_sla.ingestion import load_raw_csv
from delivery_sla.metrics import (
    build_courier_summary,
    build_enriched_summary,
    build_sensitivity_table,
)
from delivery_sla.models import PipelineConfig, PipelineResult

ELIGIBLE_COLUMNS = [
    "order_id",
    "order_date",
    "shipped_at",
    "delivered_at",
    "updated_at",
    "courier",
    "city",
    "payment_status",
    "order_status",
    "promised_days",
    "actual_transit_days",
    "sla_margin_days",
    "is_on_time",
    "delivery_status",
    "order_value",
    "dq_flags",
]

ALERT_COLUMNS = [
    "alert_type",
    "severity",
    "order_id",
    "courier",
    "delivered_month",
    "actual_transit_days",
    "promised_days",
    "order_value",
    "message",
]

STAGE_ORDER = [
    ("quarantined_missing_order_id", "Missing order_id"),
    ("excluded_exact_duplicate", "Exact duplicate rows"),
    ("excluded_superseded_snapshot", "Older snapshots (superseded by updated_at)"),
    ("quarantined_unknown_enum", "Unknown is_test_order value"),
    ("excluded_test_order", "Test / internal orders"),
    ("quarantined_unknown_category", "Unknown courier or status"),
    ("excluded_not_delivered", "Cancelled / undelivered orders"),
    ("quarantined_invalid_dates", "Invalid or out-of-order dates"),
    ("excluded_outside_month", "Delivered outside target month"),
    ("quarantined_invalid_sla", "Invalid promised_days (<= 0)"),
    ("excluded_pending_payment", "Pending payment (Paid-only policy)"),
]


def _add_flag(existing: tuple[str, ...], flag: str) -> tuple[str, ...]:
    return existing if flag in existing else (*existing, flag)


def _audit_row(
    row: pd.Series,
    disposition: str,
    reason: str,
    flags: tuple[str, ...],
    superseded_by: int | None = None,
    actual_transit_days: int | None = None,
    delivery_status: str = "",
) -> dict[str, object]:
    return {
        "raw_row_id": int(row["_raw_row_id"]),
        "order_id": row["order_id"],
        "courier": row["courier"] if pd.notna(row["courier"]) else row["raw_courier"],
        "city": row["city"] if pd.notna(row["city"]) else row["raw_city"],
        "order_status": row["order_status"] or row["raw_order_status"],
        "payment_status": row["payment_status"] or row["raw_payment_status"],
        "delivered_at": (
            row["delivered_at"].strftime("%Y-%m-%d")
            if pd.notna(row["delivered_at"])
            else row["raw_delivered_at"]
        ),
        "updated_at": (
            row["updated_at"].strftime("%Y-%m-%d")
            if pd.notna(row["updated_at"])
            else row["raw_updated_at"]
        ),
        "promised_days_raw": row["promised_days_raw"],
        "actual_transit_days": actual_transit_days,
        "delivery_status": delivery_status,
        "order_value": row["order_value"],
        "disposition": disposition,
        "reason": reason,
        "superseded_by_row_id": superseded_by,
        "dq_flags": "|".join(flags),
    }


def _classify_order(row: pd.Series, config: PipelineConfig) -> tuple[str, str, tuple[str, ...]]:
    """Run ordered eligibility gates and return (disposition, reason, updated_flags)."""
    flags = row["dq_flags"]

    if (
        pd.notna(row["order_date"])
        and pd.notna(row["delivered_at"])
        and row["delivered_at"].strftime("%Y-%m") == config.target_month
        and row["order_date"].strftime("%Y-%m") != config.target_month
    ):
        flags = _add_flag(flags, "ordered_prior_month_delivered_in_target")

    if row["is_test_order"] is None or pd.isna(row["is_test_order"]):
        return "quarantined_unknown_enum", f"Unknown is_test_order for {row['order_id']}.", flags
    if bool(row["is_test_order"]):
        if pd.notna(row["order_value"]) and float(row["order_value"]) <= 1.0:
            flags = _add_flag(flags, "low_value_test_indicator")
        return "excluded_test_order", "Test/internal order (is_test_order=Yes).", flags

    if not bool(row["courier_known"]):
        return "quarantined_unknown_category", f"Unknown courier: '{row['raw_courier']}'.", flags
    if row["order_status"] is None or pd.isna(row["order_status"]):
        return (
            "quarantined_unknown_category",
            f"Unknown order_status: '{row['raw_order_status']}'.",
            flags,
        )
    if row["payment_status"] is None or pd.isna(row["payment_status"]):
        return (
            "quarantined_unknown_category",
            f"Unknown payment_status: '{row['raw_payment_status']}'.",
            flags,
        )

    if row["order_status"] != "Delivered" or pd.isna(row["delivered_at"]):
        return (
            "excluded_not_delivered",
            f"Not delivered (status='{row['order_status']}', "
            f"delivered_at='{row['raw_delivered_at']}').",
            flags,
        )

    if pd.isna(row["order_date"]) or pd.isna(row["shipped_at"]):
        return "quarantined_invalid_dates", "Missing order_date or shipped_at.", flags
    if row["delivered_at"] < row["shipped_at"] or row["shipped_at"] < row["order_date"]:
        return (
            "quarantined_invalid_dates",
            "Out-of-order dates (expected order_date <= shipped_at <= delivered_at).",
            flags,
        )

    delivered_month = row["delivered_at"].strftime("%Y-%m")
    if delivered_month != config.target_month:
        return (
            "excluded_outside_month",
            f"Delivered in {delivered_month}, outside {config.target_month}.",
            flags,
        )

    if pd.isna(row["promised_days"]) or int(row["promised_days"]) <= 0:
        return (
            "quarantined_invalid_sla",
            f"Invalid promised_days={row['raw_promised_days']!r} (must be > 0).",
            flags,
        )

    if row["payment_status"] != "Paid":
        if not config.include_pending_payment:
            return (
                "excluded_pending_payment",
                f"payment_status='{row['payment_status']}' excluded (Paid-only filter).",
                flags,
            )
        flags = _add_flag(flags, "included_non_paid_delivered_order")

    return "eligible", f"Eligible delivery in {config.target_month}.", flags


def execute_core_pipeline(
    cleaned_df: pd.DataFrame,
    config: PipelineConfig,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, list[str]]:
    """Deduplicate, apply eligibility gates, build audit log, waterfall, and alerts."""
    compare_cols = [
        *DEDUP_COMPARE_COLUMNS,
        *(c for c in ("customer_id", "order_value") if c in cleaned_df.columns),
    ]
    audit_rows: list[dict[str, object]] = []

    missing_mask = cleaned_df["order_id"] == ""
    for _, row in cleaned_df[missing_mask].iterrows():
        audit_rows.append(
            _audit_row(row, "quarantined_missing_order_id", "Missing order_id.", row["dq_flags"])
        )
    active = cleaned_df[~missing_mask].copy()

    # Exact duplicates: keep earliest raw row ID deterministically.
    active = active.sort_values([*compare_cols, "_raw_row_id"], na_position="first")
    exact_dup_mask = active.duplicated(subset=compare_cols, keep="first")
    keeper_ids = active[~exact_dup_mask].set_index(compare_cols)["_raw_row_id"].to_dict()

    for _, row in active[exact_dup_mask].iterrows():
        key = tuple(row[c] for c in compare_cols)
        winner_id = int(keeper_ids[key])
        audit_rows.append(
            _audit_row(
                row,
                "excluded_exact_duplicate",
                f"Exact duplicate of raw row {winner_id}.",
                _add_flag(row["dq_flags"], "exact_duplicate_row"),
                superseded_by=winner_id,
            )
        )
    active = active[~exact_dup_mask].copy()

    # Conflicting snapshots for one order_id: keep latest updated_at (NaT loses).
    sort_cols = [
        "order_id",
        "updated_at",
        "status_rank",
        "payment_rank",
        *compare_cols,
        "_raw_row_id",
    ]
    active = active.sort_values(sort_cols, na_position="first")
    superseded_mask = active.duplicated(subset=["order_id"], keep="last")
    latest_ids = active[~superseded_mask].set_index("order_id")["_raw_row_id"].to_dict()

    for _, row in active[superseded_mask].iterrows():
        winner_id = int(latest_ids[row["order_id"]])
        audit_rows.append(
            _audit_row(
                row,
                "excluded_superseded_snapshot",
                f"Older snapshot replaced by raw row {winner_id} (newer updated_at).",
                _add_flag(row["dq_flags"], "superseded_snapshot"),
                superseded_by=winner_id,
            )
        )
    unique_orders = active[~superseded_mask].copy()

    eligible_rows: list[dict[str, object]] = []
    alert_rows: list[dict[str, object]] = []
    target_couriers: set[str] = set()

    for _, row in unique_orders.iterrows():
        disposition, reason, flags = _classify_order(row, config)

        if (
            bool(row["courier_known"])
            and row["is_test_order"] is False
            and row["order_status"] == "Delivered"
            and pd.notna(row["delivered_at"])
            and row["delivered_at"].strftime("%Y-%m") == config.target_month
            and disposition != "quarantined_invalid_sla"
        ):
            target_couriers.add(str(row["courier"]))

        transit_days: int | None = None
        delivery_status = ""
        if disposition == "eligible":
            transit_days = int((row["delivered_at"] - row["shipped_at"]).days)
            promised = int(row["promised_days"])
            is_on_time = transit_days <= promised
            delivery_status = "On Time" if is_on_time else "Late"
            eligible_rows.append(
                {
                    "order_id": row["order_id"],
                    "order_date": row["order_date"],
                    "shipped_at": row["shipped_at"],
                    "delivered_at": row["delivered_at"],
                    "updated_at": row["updated_at"],
                    "courier": str(row["courier"]),
                    "city": str(row["city"]) if row["city_known"] else str(row["raw_city"]),
                    "payment_status": str(row["payment_status"]),
                    "order_status": str(row["order_status"]),
                    "promised_days": promised,
                    "actual_transit_days": transit_days,
                    "sla_margin_days": promised - transit_days,
                    "is_on_time": is_on_time,
                    "delivery_status": delivery_status,
                    "order_value": row["order_value"],
                    "dq_flags": "|".join(flags),
                }
            )

        audit_rows.append(
            _audit_row(
                row,
                disposition,
                reason,
                flags,
                actual_transit_days=transit_days,
                delivery_status=delivery_status,
            )
        )

        # Alerts for late cross-month deliveries and quarantined negative/zero SLA values.
        if (
            disposition == "excluded_outside_month"
            and pd.notna(row["promised_days"])
            and int(row["promised_days"]) > 0
            and pd.notna(row["delivered_at"])
            and pd.notna(row["shipped_at"])
        ):
            late_transit = int((row["delivered_at"] - row["shipped_at"]).days)
            promised = int(row["promised_days"])
            if late_transit > promised:
                alert_rows.append(
                    {
                        "alert_type": "cross_month_late_delivery",
                        "severity": "HIGH",
                        "order_id": row["order_id"],
                        "courier": row["courier"],
                        "delivered_month": row["delivered_at"].strftime("%Y-%m"),
                        "actual_transit_days": late_transit,
                        "promised_days": promised,
                        "order_value": row["order_value"],
                        "message": (
                            f"Order {row['order_id']} ({row['courier']}) took {late_transit}d "
                            f"vs {promised}d promised (+{late_transit - promised}d late); "
                            f"hits {row['delivered_at'].strftime('%Y-%m')} SLA."
                        ),
                    }
                )
        elif disposition == "quarantined_invalid_sla":
            alert_rows.append(
                {
                    "alert_type": "invalid_promised_days",
                    "severity": "MEDIUM",
                    "order_id": row["order_id"],
                    "courier": row["courier"],
                    "delivered_month": row["delivered_at"].strftime("%Y-%m"),
                    "actual_transit_days": int((row["delivered_at"] - row["shipped_at"]).days),
                    "promised_days": row["promised_days_raw"],
                    "order_value": row["order_value"],
                    "message": (
                        f"Order {row['order_id']} quarantined for "
                        f"promised_days={row['raw_promised_days']!r} (add CHECK > 0)."
                    ),
                }
            )

    eligible_df = (
        pd.DataFrame.from_records(eligible_rows, columns=ELIGIBLE_COLUMNS)
        .sort_values(["delivered_at", "order_id"])
        .reset_index(drop=True)
    )
    audit_log_df = (
        pd.DataFrame.from_records(audit_rows).sort_values("raw_row_id").reset_index(drop=True)
    )
    audit_log_df["superseded_by_row_id"] = audit_log_df["superseded_by_row_id"].astype("Int64")
    audit_log_df["actual_transit_days"] = audit_log_df["actual_transit_days"].astype("Int64")
    alerts_df = pd.DataFrame.from_records(alert_rows, columns=ALERT_COLUMNS)

    if len(audit_log_df) != len(cleaned_df):
        raise ValueError(
            f"Row count mismatch: {len(cleaned_df)} raw vs {len(audit_log_df)} audited."
        )
    if int((audit_log_df["disposition"] == "eligible").sum()) != len(eligible_df):
        raise ValueError("Eligible count mismatch between audit log and eligible dataframe.")
    if not eligible_df["order_id"].is_unique:
        raise ValueError("Duplicate order_id found in eligible orders.")

    reconciliation_df = _build_reconciliation(audit_log_df, len(cleaned_df))
    return eligible_df, audit_log_df, reconciliation_df, alerts_df, sorted(target_couriers)


def _build_reconciliation(audit_log_df: pd.DataFrame, raw_count: int) -> pd.DataFrame:
    remaining = raw_count
    rows: list[dict[str, object]] = [
        {
            "step": 0,
            "stage": "raw_input",
            "label": "Raw CSV records",
            "rows_delta": raw_count,
            "rows_remaining": remaining,
            "order_ids": "",
        }
    ]
    step = 1
    for code, label in STAGE_ORDER:
        subset = audit_log_df[audit_log_df["disposition"] == code]
        if subset.empty:
            continue
        remaining -= len(subset)
        rows.append(
            {
                "step": step,
                "stage": code,
                "label": label,
                "rows_delta": -len(subset),
                "rows_remaining": remaining,
                "order_ids": ", ".join(sorted(str(x) for x in subset["order_id"] if str(x))),
            }
        )
        step += 1

    eligible_sub = audit_log_df[audit_log_df["disposition"] == "eligible"]
    rows.append(
        {
            "step": step,
            "stage": "eligible",
            "label": "Eligible delivered orders",
            "rows_delta": 0,
            "rows_remaining": len(eligible_sub),
            "order_ids": ", ".join(sorted(str(x) for x in eligible_sub["order_id"])),
        }
    )
    if remaining != len(eligible_sub):
        raise ValueError("Reconciliation table does not balance to eligible orders.")
    return pd.DataFrame.from_records(rows)


def run_pipeline(input_path: Path, config: PipelineConfig | None = None) -> PipelineResult:
    """Run the full delivery SLA pipeline and compare alternative rule scenarios."""
    cfg = config or PipelineConfig()
    raw_df, schema_report, file_hash = load_raw_csv(input_path)
    cleaned_df = clean_and_flag(raw_df, cfg)
    eligible_df, audit_log_df, reconciliation_df, alerts_df, target_couriers = (
        execute_core_pipeline(cleaned_df, cfg)
    )

    summary_df = build_courier_summary(eligible_df, target_couriers=target_couriers)
    enriched_df = build_enriched_summary(
        eligible_df,
        target_couriers=target_couriers,
        low_sample_threshold=cfg.low_sample_threshold,
    )

    # Zero-eligible couriers must never silently show 0.0 on_time_rate.
    zero_rows = summary_df["eligible_orders"] == 0
    if not summary_df.empty and summary_df.loc[zero_rows, "on_time_rate"].notna().any():
        raise ValueError("Couriers with 0 eligible orders must have NaN on_time_rate.")

    scenarios = [
        (
            SCENARIO_INCLUDE_PENDING,
            "primary_default" if cfg.include_pending_payment else "alternative",
            "Include Pending-payment Delivered orders (courier speed view)",
            replace(cfg, include_pending_payment=True, coerce_negative_promised_days=False),
        ),
        (
            SCENARIO_PAID_ONLY,
            "primary_default" if not cfg.include_pending_payment else "sensitivity",
            "Exclude non-Paid Delivered orders (Paid-only view)",
            replace(cfg, include_pending_payment=False, coerce_negative_promised_days=False),
        ),
        (
            SCENARIO_ABS_REF,
            "reference_only",
            "Reference only: if negative promised_days were flipped via abs()",
            replace(cfg, include_pending_payment=True, coerce_negative_promised_days=True),
        ),
    ]
    scenario_summaries: list[tuple[str, str, str, pd.DataFrame]] = []
    for scenario_id, role, description, scenario_cfg in scenarios:
        s_cleaned = clean_and_flag(raw_df, scenario_cfg)
        s_eligible, _, _, _, s_couriers = execute_core_pipeline(s_cleaned, scenario_cfg)
        scenario_summaries.append(
            (scenario_id, role, description, build_courier_summary(s_eligible, s_couriers))
        )
    sensitivity_df = build_sensitivity_table(scenario_summaries)

    return PipelineResult(
        config=cfg,
        schema_report=schema_report,
        input_sha256=file_hash,
        raw_df=raw_df,
        cleaned_df=cleaned_df,
        eligible_df=eligible_df,
        audit_log_df=audit_log_df,
        reconciliation_df=reconciliation_df,
        alerts_df=alerts_df,
        summary_df=summary_df,
        enriched_df=enriched_df,
        sensitivity_df=sensitivity_df,
    )
