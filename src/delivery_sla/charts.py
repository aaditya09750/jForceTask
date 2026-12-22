"""Matplotlib charts exported at 300 DPI."""

from __future__ import annotations

import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.patches import Patch

from delivery_sla.config import SCENARIO_INCLUDE_PENDING, SCENARIO_PAID_ONLY

# Color palette
BLUE = "#0072B2"
GREEN = "#009E73"
RED_ORANGE = "#D55E00"
AMBER = "#E69F00"
SLATE = "#4A5568"
LIGHT_GRAY = "#E2E8F0"
DARK_TEXT = "#1A202C"
MUTED_TEXT = "#64748B"

STAGE_LABELS = {
    "raw_input": "Raw CSV\nRows",
    "quarantined_missing_order_id": "Missing\norder_id",
    "excluded_exact_duplicate": "Exact\nDuplicate",
    "excluded_superseded_snapshot": "Older\nSnapshot",
    "quarantined_unknown_enum": "Unknown\nTest Flag",
    "excluded_test_order": "Test\nOrder",
    "quarantined_unknown_category": "Unknown\nCategory",
    "excluded_not_delivered": "Cancelled /\nNo Delivery",
    "quarantined_invalid_dates": "Invalid\nDates",
    "excluded_outside_month": "Outside\nMonth",
    "quarantined_invalid_sla": "Invalid SLA\n(<= 0 days)",
    "excluded_pending_payment": "Pending\nPayment",
    "eligible": "Eligible\nOrders",
}

DQ_FLAG_LABELS = {
    "courier_case_normalized": "Courier casing mismatch",
    "courier_alias_normalized": "Courier alias (e.g. Bluedart)",
    "city_alias_normalized": "City alias (e.g. Bangalore)",
    "payment_status_case_normalized": "Payment status casing",
    "order_status_case_normalized": "Order status casing",
    "exact_duplicate_row": "Exact duplicate row",
    "superseded_snapshot": "Conflicting duplicate snapshot",
    "negative_promised_days": "Negative promised_days",
    "zero_promised_days": "Zero promised_days",
    "invalid_promised_days_non_numeric": "Non-numeric promised_days",
    "unknown_courier": "Unknown courier",
    "unknown_city": "Unknown city",
    "unknown_payment_status": "Unknown payment_status",
    "unknown_order_status": "Unknown order_status",
    "included_non_paid_delivered_order": "Delivered with Pending payment",
}

DQ_DISP_LABELS = {
    "excluded_test_order": "Test order in raw extract",
    "excluded_not_delivered": "Cancelled / blank delivered_at",
    "excluded_outside_month": "Delivered in next month",
    "quarantined_invalid_dates": "Invalid or reversed dates",
}


def _new_fig(figsize: tuple[float, float]) -> tuple[Figure, Axes]:
    plt.rcParams.update(
        {
            "figure.facecolor": "#FFFFFF",
            "axes.facecolor": "#FFFFFF",
            "axes.edgecolor": "#CBD5E1",
            "axes.linewidth": 0.8,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "grid.color": "#E2E8F0",
            "grid.linewidth": 0.7,
            "grid.alpha": 0.8,
            "font.family": "DejaVu Sans",
            "font.size": 10,
            "axes.labelsize": 10,
            "xtick.labelsize": 9.5,
            "ytick.labelsize": 9.5,
            "savefig.dpi": 300,
        }
    )
    return plt.subplots(figsize=figsize)


def _finish_chart(
    fig: Figure,
    ax: Axes,
    title: str,
    subtitle: str,
    output_path: Path,
    footer: str = "",
    title_x: float = 0.06,
) -> Path:
    fig.suptitle(
        title,
        x=title_x,
        y=0.97,
        ha="left",
        fontsize=12.8,
        fontweight="bold",
        color=DARK_TEXT,
    )
    ax.set_title(subtitle, loc="left", pad=14, fontsize=9.3, color=MUTED_TEXT)
    bottom_pad = 0.04 if footer else 0.02
    if footer:
        fig.text(title_x, 0.012, footer, fontsize=8, color=MUTED_TEXT)
    fig.tight_layout(rect=(0, bottom_pad, 1, 0.92))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path)
    plt.close(fig)
    return output_path


def plot_eligibility_waterfall(
    reconciliation_df: pd.DataFrame,
    target_month: str,
    output_path: Path,
    source_name: str = "input CSV",
) -> Path:
    """Waterfall from raw CSV row count down to eligible orders."""
    fig, ax = _new_fig((11.0, 5.4))

    labels = [
        STAGE_LABELS.get(str(s), str(s).replace("_", "\n").title())
        for s in reconciliation_df["stage"]
    ]
    raw_count = int(reconciliation_df.iloc[0]["rows_remaining"])
    eligible_count = int(reconciliation_df.iloc[-1]["rows_remaining"])
    dropped_count = raw_count - eligible_count

    bottoms, heights, colors = [], [], []
    for _, row in reconciliation_df.iterrows():
        stage = str(row["stage"])
        remaining = int(row["rows_remaining"])
        if stage == "raw_input":
            bottoms.append(0)
            heights.append(remaining)
            colors.append(SLATE)
        elif stage == "eligible":
            bottoms.append(0)
            heights.append(remaining)
            colors.append(GREEN)
        else:
            bottoms.append(remaining)
            heights.append(abs(int(row["rows_delta"])))
            colors.append(AMBER if stage.startswith("quarantined_") else RED_ORANGE)

    x = np.arange(len(labels))
    bars = ax.bar(x, heights, bottom=bottoms, color=colors, width=0.62, zorder=3, edgecolor="white")

    # Connector lines
    for i in range(len(x) - 1):
        level = int(reconciliation_df.iloc[i]["rows_remaining"])
        ax.plot([x[i] + 0.31, x[i + 1] - 0.31], [level, level], color="#94A3B8", lw=0.9, ls="--")

    for i, (bar, (_, row)) in enumerate(zip(bars, reconciliation_df.iterrows(), strict=True)):
        stage = str(row["stage"])
        remaining = int(row["rows_remaining"])
        oids = str(row["order_ids"]).strip()
        if stage in ("raw_input", "eligible"):
            text, y_pos, size = f"{remaining}", remaining + 0.22, 11
        else:
            delta = int(row["rows_delta"])
            text = f"{delta}\n({oids})" if oids and len(oids) <= 14 else f"{delta}"
            y_pos, size = bottoms[i] + heights[i] + 0.16, 8.5
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            y_pos,
            text,
            ha="center",
            va="bottom",
            fontsize=size,
            fontweight="bold",
            color=DARK_TEXT,
        )

    pct_dropped = (dropped_count / raw_count * 100.0) if raw_count else 0.0
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=8.8)
    ax.set_ylabel("Order Records")
    ax.set_ylim(0, raw_count * 1.25)
    ax.xaxis.grid(False)
    ax.legend(
        handles=[
            Patch(facecolor=SLATE, label="Raw rows"),
            Patch(facecolor=RED_ORANGE, label="Excluded (dup / scope)"),
            Patch(facecolor=AMBER, label="Quarantined (bad data)"),
            Patch(facecolor=GREEN, label="Eligible orders"),
        ],
        loc="upper right",
        frameon=True,
        framealpha=0.95,
        fontsize=8.5,
    )

    return _finish_chart(
        fig,
        ax,
        title=(
            f"{dropped_count} of {raw_count} raw rows ({pct_dropped:.0f}%) dropped "
            f"before {target_month} SLA math"
        ),
        subtitle="Step-by-step cleanup from raw CSV to eligible delivered orders",
        footer=(
            f"Source: {source_name} "
            f"({raw_count} raw = {eligible_count} eligible + {dropped_count} removed)"
        ),
        output_path=output_path,
    )


def plot_courier_sla_with_ci(
    enriched_df: pd.DataFrame,
    sensitivity_df: pd.DataFrame,
    target_month: str,
    include_pending_payment: bool,
    output_path: Path,
) -> Path:
    """Bar chart of on-time delivery rate with Wilson 95% intervals."""
    fig, ax = _new_fig((9.8, 5.5))
    if enriched_df.empty:
        ax.text(0.5, 0.5, f"No eligible deliveries in {target_month}", ha="center", va="center")
        return _finish_chart(fig, ax, f"On-time rate ({target_month})", "No data", output_path)

    couriers = enriched_df["courier"].tolist()
    x = np.arange(len(couriers))
    rates = [float(r) * 100.0 if pd.notna(r) else 0.0 for r in enriched_df["on_time_rate"]]
    ci_lows = [
        float(v) * 100.0 if pd.notna(v) else float("nan") for v in enriched_df["wilson_ci_low"]
    ]
    ci_highs = [
        float(v) * 100.0 if pd.notna(v) else float("nan") for v in enriched_df["wilson_ci_high"]
    ]
    colors = [
        LIGHT_GRAY if int(n) == 0 else (GREEN if float(r) >= 0.8 else BLUE)
        for n, r in zip(enriched_df["eligible_orders"], enriched_df["on_time_rate"], strict=True)
    ]

    bars = ax.bar(x, rates, width=0.52, color=colors, edgecolor="white", zorder=3)
    for i, (rate, lo, hi, n) in enumerate(
        zip(rates, ci_lows, ci_highs, enriched_df["eligible_orders"], strict=True)
    ):
        if int(n) > 0 and not math.isnan(lo) and not math.isnan(hi):
            ax.errorbar(
                x[i],
                rate,
                yerr=[[max(0.0, rate - lo)], [max(0.0, hi - rate)]],
                fmt="none",
                ecolor=DARK_TEXT,
                elinewidth=1.6,
                capsize=7,
                capthick=1.4,
                zorder=4,
            )

    for i, (bar, (_, row)) in enumerate(zip(bars, enriched_df.iterrows(), strict=True)):
        n, k = int(row["eligible_orders"]), int(row["on_time_orders"])
        if n == 0:
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                4,
                "N/A\n(0/0 eligible)",
                ha="center",
                va="bottom",
                fontsize=8.8,
                fontweight="bold",
                color=MUTED_TEXT,
            )
            continue

        pct, lo_pct, hi_pct = float(row["on_time_rate"]) * 100.0, ci_lows[i], ci_highs[i]
        inside_bar = hi_pct >= 96
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            max(8, rates[i] / 2) if inside_bar else min(104, hi_pct + 2.5),
            f"{pct:.0f}% ({k}/{n})\n95% CI: [{lo_pct:.0f}%, {hi_pct:.0f}%]",
            ha="center",
            va="center" if inside_bar else "bottom",
            fontsize=8.8,
            fontweight="bold",
            color="white" if inside_bar else DARK_TEXT,
            bbox=(
                {"boxstyle": "round,pad=0.25", "facecolor": colors[i], "edgecolor": "none"}
                if inside_bar
                else None
            ),
            zorder=5,
        )

    ax.set_xticks(x)
    ax.set_xticklabels(
        [
            f"{c}\n(n = {int(n)})"
            for c, n in zip(couriers, enriched_df["eligible_orders"], strict=True)
        ]
    )
    ax.set_ylim(0, 114)
    ax.set_ylabel("On-Time Delivery Rate (%)")
    ax.xaxis.grid(False)

    # Footer switches cleanly depending on which payment policy is currently plotted.
    footer = "Wait for at least 30 eligible orders per courier before ranking or penalizing."
    if include_pending_payment:
        paid = sensitivity_df[sensitivity_df["scenario_id"] == SCENARIO_PAID_ONLY]
        zero_names = paid[paid["eligible_orders"] == 0]["courier"].tolist()
        if zero_names:
            footer += f" Paid-only view: {', '.join(zero_names)} drops to 0/0 (N/A, not 0%)."
    else:
        with_pending = sensitivity_df[sensitivity_df["scenario_id"] == SCENARIO_INCLUDE_PENDING]
        restored = with_pending[
            (with_pending["eligible_orders"] > 0)
            & (
                with_pending["courier"].isin(
                    enriched_df[enriched_df["eligible_orders"] == 0]["courier"]
                )
            )
        ]
        if not restored.empty:
            notes = [
                f"{r['courier']} is {int(r['on_time_orders'])}/{int(r['eligible_orders'])} "
                f"({float(r['on_time_rate']) * 100:.0f}%)"
                for _, r in restored.iterrows()
            ]
            footer += f" With pending payments included: {', '.join(notes)}."

    policy_text = (
        "Pending-payment orders included" if include_pending_payment else "Paid orders only"
    )
    low_n = bool(enriched_df["low_sample_warning"].any())
    title = (
        f"{target_month} on-time rate (too few orders to rank yet)"
        if low_n
        else f"{target_month} on-time delivery rate by courier"
    )
    return _finish_chart(
        fig,
        ax,
        title=title,
        subtitle=f"{policy_text} | whiskers show Wilson 95% confidence intervals",
        footer=footer,
        output_path=output_path,
        title_x=0.07,
    )


def plot_order_transit_vs_sla(
    eligible_df: pd.DataFrame,
    alerts_df: pd.DataFrame,
    target_month: str,
    output_path: Path,
) -> Path:
    """Scatter of actual transit days vs promised SLA against the y = x line."""
    fig, ax = _new_fig((9.8, 5.7))
    if eligible_df.empty:
        ax.text(0.5, 0.5, f"No eligible deliveries in {target_month}", ha="center", va="center")
        return _finish_chart(fig, ax, f"Order SLA check ({target_month})", "No data", output_path)

    max_val = max(
        int(eligible_df["promised_days"].max()),
        int(eligible_df["actual_transit_days"].max()),
        4,
    )
    upper = max_val + 1.0
    xs = np.linspace(0.5, upper, 100)

    ax.fill_between(xs, 0.5, xs, color=GREEN, alpha=0.09, label="On-time zone (actual <= promised)")
    ax.fill_between(
        xs, xs, upper, color=RED_ORANGE, alpha=0.09, label="Late zone (actual > promised)"
    )
    ax.plot(xs, xs, color=SLATE, linestyle="--", linewidth=1.4, label="SLA line (y = x)")

    on_time = eligible_df[eligible_df["is_on_time"]]
    late = eligible_df[~eligible_df["is_on_time"]]
    if not on_time.empty:
        ax.scatter(
            on_time["promised_days"],
            on_time["actual_transit_days"],
            s=190,
            color=GREEN,
            edgecolor="white",
            linewidth=1.5,
            zorder=4,
            label="On Time",
        )
    if not late.empty:
        ax.scatter(
            late["promised_days"],
            late["actual_transit_days"],
            s=210,
            color=RED_ORANGE,
            marker="D",
            edgecolor="white",
            linewidth=1.5,
            zorder=4,
            label="Late",
        )

    # Offset labels (especially on y = x) so text never sits on top of the dashed line.
    seen_coords: dict[tuple[int, int], int] = {}
    for _, row in eligible_df.iterrows():
        px, py = int(row["promised_days"]), int(row["actual_transit_days"])
        idx = seen_coords.get((px, py), 0)
        seen_coords[(px, py)] = idx + 1
        dx = 0.14 if px < max_val else -0.14
        ha = "left" if px < max_val else "right"
        margin = int(row["sla_margin_days"])
        if margin == 0:
            margin_txt, dy = "on boundary", -0.32 if idx % 2 == 0 else 0.34
        elif margin > 0:
            margin_txt, dy = f"{margin}d early", 0.16 if idx % 2 == 0 else -0.32
        else:
            margin_txt, dy = f"{-margin}d late", 0.18 if idx % 2 == 0 else -0.32
        pay_tag = " [Pending pay]" if row["payment_status"] != "Paid" else ""
        ax.annotate(
            f"{row['order_id']} · {row['courier']}\n({py}d vs {px}d: {margin_txt}){pay_tag}",
            xy=(px, py),
            xytext=(px + dx, py + dy),
            fontsize=8.2,
            color=DARK_TEXT,
            fontweight="bold" if not bool(row["is_on_time"]) else "normal",
            ha=ha,
            va="center",
            bbox={
                "boxstyle": "round,pad=0.22",
                "facecolor": "white",
                "edgecolor": "none",
                "alpha": 0.88,
            },
            arrowprops={"arrowstyle": "-", "color": "#94A3B8", "lw": 0.9},
            zorder=5,
        )

    if not alerts_df.empty:
        lines = ["Excluded / quarantined alerts:"]
        for _, a_row in alerts_df.iterrows():
            if a_row["alert_type"] == "cross_month_late_delivery":
                val = (
                    f", value={int(a_row['order_value'])}" if pd.notna(a_row["order_value"]) else ""
                )
                lines.append(
                    f"• {a_row['order_id']} ({a_row['courier']}): "
                    f"{int(a_row['actual_transit_days'])}d "
                    f"vs {int(a_row['promised_days'])}d ({a_row['delivered_month']}{val})"
                )
            elif a_row["alert_type"] == "invalid_promised_days":
                lines.append(
                    f"• {a_row['order_id']} ({a_row['courier']}): "
                    f"promised_days={a_row['promised_days']} quarantined"
                )
        ax.text(
            0.98,
            0.04,
            "\n".join(lines),
            transform=ax.transAxes,
            ha="right",
            va="bottom",
            fontsize=8,
            color=DARK_TEXT,
            bbox={
                "boxstyle": "round,pad=0.5",
                "facecolor": "#FFFBEB",
                "edgecolor": AMBER,
                "lw": 1.1,
            },
        )

    ax.set_xlim(0.5, upper + 0.35)
    ax.set_ylim(0.5, upper)
    ax.set_xticks(range(1, int(math.ceil(upper))))
    ax.set_yticks(range(1, int(math.ceil(upper))))
    ax.set_xlabel("Promised Delivery Days")
    ax.set_ylabel("Actual Transit Days (delivered_at - shipped_at)")
    ax.legend(loc="upper left", frameon=True, framealpha=0.95, fontsize=8.5)

    n_on_time = len(on_time)
    return _finish_chart(
        fig,
        ax,
        title=(
            f"Actual transit vs promised days ({target_month}): "
            f"{n_on_time} of {len(eligible_df)} on time"
        ),
        subtitle="On or below the dashed line counts as On Time",
        output_path=output_path,
        title_x=0.07,
    )


def plot_data_quality_issues(
    audit_log_df: pd.DataFrame,
    undocumented_columns: tuple[str, ...],
    output_path: Path,
) -> Path:
    """Horizontal bar count of data issues found in the raw CSV."""
    counts: dict[str, int] = {}
    for flags_str in audit_log_df["dq_flags"].fillna("").astype(str):
        for flag in flags_str.split("|"):
            if flag in DQ_FLAG_LABELS:
                label = DQ_FLAG_LABELS[flag]
                counts[label] = counts.get(label, 0) + 1

    for disp, label in DQ_DISP_LABELS.items():
        n = int((audit_log_df["disposition"] == disp).sum())
        if n > 0:
            counts[label] = n

    if undocumented_columns:
        counts[f"Undocumented columns ({', '.join(undocumented_columns)})"] = len(
            undocumented_columns
        )

    fig, ax = _new_fig((10.0, 5.4))
    if not counts:
        ax.text(0.5, 0.5, "No data issues found", ha="center", va="center")
        return _finish_chart(fig, ax, "Raw CSV data check", "Clean extract", output_path)

    items = sorted(counts.items(), key=lambda kv: (kv[1], kv[0]))
    labels = [k for k, _ in items]
    vals = [v for _, v in items]
    y = np.arange(len(labels))

    colors = [
        RED_ORANGE
        if any(tok in lbl.lower() for tok in ("promised_days", "duplicate", "snapshot"))
        else (
            AMBER
            if any(tok in lbl.lower() for tok in ("undocumented", "pending", "invalid"))
            else BLUE
        )
        for lbl in labels
    ]
    bars = ax.barh(y, vals, color=colors, height=0.62, zorder=3)
    for bar, val in zip(bars, vals, strict=True):
        ax.text(
            val + 0.08,
            bar.get_y() + bar.get_height() / 2,
            str(val),
            va="center",
            ha="left",
            fontweight="bold",
            fontsize=9.2,
            color=DARK_TEXT,
        )

    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=9)
    ax.set_xlabel("Count (rows or columns)")
    ax.set_xlim(0, max(vals) + 0.9)
    ax.xaxis.set_major_locator(plt.MaxNLocator(integer=True))
    ax.yaxis.grid(False)
    ax.legend(
        handles=[
            Patch(facecolor=RED_ORANGE, label="Data bugs (dups / bad SLA)"),
            Patch(facecolor=AMBER, label="Schema or rule ambiguity"),
            Patch(facecolor=BLUE, label="Cleanup / scope items"),
        ],
        loc="lower right",
        frameon=True,
        framealpha=0.95,
        fontsize=8.3,
    )

    return _finish_chart(
        fig,
        ax,
        title=f"Data issues found in the raw CSV ({len(audit_log_df)} rows, {sum(vals)} flags)",
        subtitle=(
            "Top upstream fixes: promised_days > 0, unique order snapshots, standard courier names"
        ),
        output_path=output_path,
    )


def generate_all_charts(
    reconciliation_df: pd.DataFrame,
    enriched_df: pd.DataFrame,
    sensitivity_df: pd.DataFrame,
    eligible_df: pd.DataFrame,
    audit_log_df: pd.DataFrame,
    alerts_df: pd.DataFrame,
    undocumented_columns: tuple[str, ...],
    target_month: str,
    include_pending_payment: bool,
    charts_dir: Path,
    source_name: str = "input CSV",
) -> list[Path]:
    """Generate all 4 PNG charts in charts_dir."""
    charts_dir.mkdir(parents=True, exist_ok=True)
    return [
        plot_eligibility_waterfall(
            reconciliation_df,
            target_month,
            charts_dir / "01_eligibility_waterfall.png",
            source_name=source_name,
        ),
        plot_courier_sla_with_ci(
            enriched_df,
            sensitivity_df,
            target_month,
            include_pending_payment,
            charts_dir / "02_courier_sla_with_ci.png",
        ),
        plot_order_transit_vs_sla(
            eligible_df, alerts_df, target_month, charts_dir / "03_order_transit_vs_sla.png"
        ),
        plot_data_quality_issues(
            audit_log_df, undocumented_columns, charts_dir / "04_data_quality_issues.png"
        ),
    ]
