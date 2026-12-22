"""Courier SLA aggregations, Wilson 95% confidence intervals, and sensitivity table."""

from __future__ import annotations

import math

import pandas as pd

from delivery_sla.config import PRIMARY_SUMMARY_COLUMNS, WILSON_Z_95


def wilson_ci(successes: int, total: int, z: float = WILSON_Z_95) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion; returns (nan, nan) when total == 0."""
    if total < 0 or successes < 0 or successes > total:
        raise ValueError(f"Invalid binomial counts: successes={successes}, total={total}")
    if total == 0:
        return (float("nan"), float("nan"))

    p_hat = successes / total
    z_sq = z * z
    denom = 1.0 + z_sq / total
    center = (p_hat + z_sq / (2.0 * total)) / denom
    half_width = (z * math.sqrt((p_hat * (1.0 - p_hat) + z_sq / (4.0 * total)) / total)) / denom
    return (max(0.0, center - half_width), min(1.0, center + half_width))


def _all_couriers(eligible_df: pd.DataFrame, target_couriers: list[str] | None) -> list[str]:
    return sorted(
        set(target_couriers or []) | set(eligible_df["courier"].dropna().astype(str).tolist())
    )


def build_courier_summary(
    eligible_df: pd.DataFrame,
    target_couriers: list[str] | None = None,
) -> pd.DataFrame:
    """Return the exact 4-column dataframe requested by the prompt."""
    couriers = _all_couriers(eligible_df, target_couriers)
    if not couriers:
        return pd.DataFrame(columns=list(PRIMARY_SUMMARY_COLUMNS))

    grouped = (
        eligible_df.groupby("courier", as_index=True)
        .agg(
            eligible_orders=("order_id", "count"),
            on_time_orders=("is_on_time", "sum"),
        )
        .reindex(couriers, fill_value=0)
    )
    grouped["eligible_orders"] = grouped["eligible_orders"].astype(int)
    grouped["on_time_orders"] = grouped["on_time_orders"].astype(int)
    # Leave 0-eligible couriers as NaN instead of reporting a misleading 0.0 rate.
    grouped["on_time_rate"] = (
        grouped["on_time_orders"] / grouped["eligible_orders"].where(grouped["eligible_orders"] > 0)
    ).round(4)

    return (
        grouped.reset_index(names="courier")
        .sort_values(["eligible_orders", "courier"], ascending=[False, True])
        .reset_index(drop=True)[list(PRIMARY_SUMMARY_COLUMNS)]
    )


def build_enriched_summary(
    eligible_df: pd.DataFrame,
    target_couriers: list[str] | None = None,
    low_sample_threshold: int = 30,
) -> pd.DataFrame:
    """Add transit averages, SLA margins, Wilson 95% CIs, and a low-n flag."""
    base = build_courier_summary(eligible_df, target_couriers=target_couriers)
    if base.empty:
        return base.assign(
            late_orders=pd.Series(dtype="int64"),
            avg_transit_days=pd.Series(dtype="float64"),
            median_transit_days=pd.Series(dtype="float64"),
            avg_sla_margin_days=pd.Series(dtype="float64"),
            wilson_ci_low=pd.Series(dtype="float64"),
            wilson_ci_high=pd.Series(dtype="float64"),
            low_sample_warning=pd.Series(dtype="bool"),
        )

    transit_stats = eligible_df.groupby("courier", as_index=True).agg(
        avg_transit_days=("actual_transit_days", "mean"),
        median_transit_days=("actual_transit_days", "median"),
        avg_sla_margin_days=("sla_margin_days", "mean"),
    )
    merged = base.merge(transit_stats, on="courier", how="left")
    for col in ("avg_transit_days", "median_transit_days", "avg_sla_margin_days"):
        merged[col] = merged[col].round(2)

    merged["late_orders"] = merged["eligible_orders"] - merged["on_time_orders"]
    cis = [
        wilson_ci(int(k), int(n))
        for k, n in zip(merged["on_time_orders"], merged["eligible_orders"], strict=True)
    ]
    merged["wilson_ci_low"] = [
        round(lo, 4) if not math.isnan(lo) else float("nan") for lo, _ in cis
    ]
    merged["wilson_ci_high"] = [
        round(hi, 4) if not math.isnan(hi) else float("nan") for _, hi in cis
    ]
    merged["low_sample_warning"] = merged["eligible_orders"] < low_sample_threshold

    col_order = [
        "courier",
        "eligible_orders",
        "on_time_orders",
        "late_orders",
        "on_time_rate",
        "avg_transit_days",
        "median_transit_days",
        "avg_sla_margin_days",
        "wilson_ci_low",
        "wilson_ci_high",
        "low_sample_warning",
    ]
    return merged[col_order]


def build_sensitivity_table(
    scenario_summaries: list[tuple[str, str, str, pd.DataFrame]],
) -> pd.DataFrame:
    """Stack (scenario_id, role, description, summary_df) rows into one comparison table."""
    frames: list[pd.DataFrame] = []
    for scenario_id, role, description, summary_df in scenario_summaries:
        if summary_df.empty:
            continue
        frame = summary_df.copy()
        frame.insert(0, "description", description)
        frame.insert(0, "role", role)
        frame.insert(0, "scenario_id", scenario_id)
        frames.append(frame)

    if not frames:
        return pd.DataFrame(
            columns=["scenario_id", "role", "description", *PRIMARY_SUMMARY_COLUMNS]
        )
    return pd.concat(frames, ignore_index=True)
