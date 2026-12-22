"""CLI entrypoint and output writer for delivery SLA analysis."""

from __future__ import annotations

import argparse
import json
import logging
import re
from datetime import UTC, datetime
from pathlib import Path

from delivery_sla.charts import generate_all_charts
from delivery_sla.config import DEFAULT_DATE_FORMAT, DEFAULT_TARGET_MONTH, LOW_SAMPLE_THRESHOLD
from delivery_sla.models import PipelineConfig, PipelineResult
from delivery_sla.pipeline import run_pipeline

LOGGER = logging.getLogger("delivery_sla")
_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _parse_bool_flag(raw: str) -> bool:
    lowered = raw.strip().lower()
    if lowered in ("true", "1", "yes"):
        return True
    if lowered in ("false", "0", "no"):
        return False
    raise argparse.ArgumentTypeError("Expected 'true' or 'false'.")


def _parse_month(raw: str) -> str:
    cleaned = raw.strip()
    if not _MONTH_RE.match(cleaned):
        raise argparse.ArgumentTypeError(f"Expected YYYY-MM format, got {raw!r}.")
    return cleaned


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="delivery-sla",
        description="Calculate courier on-time delivery rate and generate charts.",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("task1_marketplace_delivery_sla_raw.csv"),
        help="Path to raw delivery CSV.",
    )
    parser.add_argument(
        "--month",
        type=_parse_month,
        default=DEFAULT_TARGET_MONTH,
        help="Target delivery month (YYYY-MM, default: 2026-05).",
    )
    parser.add_argument(
        "--include-pending-payment",
        type=_parse_bool_flag,
        default=True,
        help="Include Delivered orders with Pending payment (true|false, default: true).",
    )
    parser.add_argument(
        "--date-format",
        type=str,
        default=DEFAULT_DATE_FORMAT,
        help="strptime format for date columns (default: %%d-%%m-%%y).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("outputs"),
        help="Folder where CSVs, run_metadata.json, and charts are saved.",
    )
    parser.add_argument(
        "--skip-charts",
        action="store_true",
        help="Skip saving PNG charts.",
    )
    return parser


def write_outputs(
    result: PipelineResult,
    output_dir: Path,
    skip_charts: bool,
    source_name: str = "input CSV",
) -> list[Path]:
    """Save CSV tables, run_metadata.json, and optional charts."""
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    tables = {
        "courier_summary.csv": result.summary_df,
        "courier_summary_enriched.csv": result.enriched_df,
        "reconciliation.csv": result.reconciliation_df,
        "audit_log.csv": result.audit_log_df,
        "sensitivity_analysis.csv": result.sensitivity_df,
        "operational_alerts.csv": result.alerts_df,
    }
    for filename, df in tables.items():
        path = output_dir / filename
        df.to_csv(path, index=False, na_rep="NaN")
        written.append(path)

    metadata = {
        "generated_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "input_sha256": result.input_sha256,
        "config": {
            "target_month": result.config.target_month,
            "include_pending_payment": result.config.include_pending_payment,
            "date_format": result.config.date_format,
            "low_sample_threshold": result.config.low_sample_threshold,
        },
        "row_counts": {
            "raw_rows": int(len(result.raw_df)),
            "eligible_rows": int(len(result.eligible_df)),
            "removed_rows": int(len(result.raw_df) - len(result.eligible_df)),
            "operational_alerts": int(len(result.alerts_df)),
        },
        "schema_report": {
            "raw_columns": list(result.schema_report.raw_columns),
            "missing_columns": list(result.schema_report.missing_columns),
            "undocumented_columns": list(result.schema_report.undocumented_columns),
            "trimmed_header_columns": list(result.schema_report.trimmed_header_columns),
        },
    }
    meta_path = output_dir / "run_metadata.json"
    meta_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    written.append(meta_path)

    if not skip_charts:
        written.extend(
            generate_all_charts(
                reconciliation_df=result.reconciliation_df,
                enriched_df=result.enriched_df,
                sensitivity_df=result.sensitivity_df,
                eligible_df=result.eligible_df,
                audit_log_df=result.audit_log_df,
                alerts_df=result.alerts_df,
                undocumented_columns=result.schema_report.undocumented_columns,
                target_month=result.config.target_month,
                include_pending_payment=result.config.include_pending_payment,
                charts_dir=output_dir / "charts",
                source_name=source_name,
            )
        )
    return written


def _log_summary(result: PipelineResult) -> None:
    LOGGER.info(
        "%d raw rows -> %d eligible orders (%d removed) for %s (include_pending=%s).",
        len(result.raw_df),
        len(result.eligible_df),
        len(result.raw_df) - len(result.eligible_df),
        result.config.target_month,
        result.config.include_pending_payment,
    )
    if result.schema_report.undocumented_columns:
        LOGGER.warning(
            "Undocumented columns in CSV: %s",
            list(result.schema_report.undocumented_columns),
        )
    for _, alert in result.alerts_df.iterrows():
        LOGGER.warning("[%s] %s", alert["severity"], alert["message"])
    if not result.enriched_df.empty and result.enriched_df["low_sample_warning"].any():
        low_couriers = result.enriched_df[result.enriched_df["low_sample_warning"]][
            "courier"
        ].tolist()
        LOGGER.warning(
            "Small sample (n < %d) for %s. Avoid ranking couriers on this alone.",
            LOW_SAMPLE_THRESHOLD,
            low_couriers,
        )


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = build_parser().parse_args(argv)
    config = PipelineConfig(
        target_month=args.month,
        include_pending_payment=args.include_pending_payment,
        date_format=args.date_format,
    )
    result = run_pipeline(args.input, config=config)
    written = write_outputs(
        result,
        output_dir=args.output_dir,
        skip_charts=args.skip_charts,
        source_name=args.input.name,
    )
    _log_summary(result)

    print(f"\n=== {config.target_month} Delivery SLA Summary ===")
    if result.summary_df.empty:
        print("(no eligible orders for target month)")
    else:
        print(result.summary_df.to_string(index=False, na_rep="NaN"))

    print(f"\nSaved {len(written)} files to {args.output_dir.resolve()}")
    return 0
