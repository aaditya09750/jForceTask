"""Data classes for pipeline config, header checks, and results."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from delivery_sla.config import (
    DEFAULT_DATE_FORMAT,
    DEFAULT_TARGET_MONTH,
    LOW_SAMPLE_THRESHOLD,
)


@dataclass(frozen=True)
class PipelineConfig:
    """Parameters for a single SLA run."""

    target_month: str = DEFAULT_TARGET_MONTH
    include_pending_payment: bool = True
    date_format: str = DEFAULT_DATE_FORMAT
    low_sample_threshold: int = LOW_SAMPLE_THRESHOLD
    coerce_negative_promised_days: bool = False  # Only True for reference sensitivity row.


@dataclass(frozen=True)
class SchemaReport:
    """Comparison of CSV headers against the documented prompt columns."""

    raw_columns: tuple[str, ...]
    missing_columns: tuple[str, ...]
    undocumented_columns: tuple[str, ...]
    duplicate_columns: tuple[str, ...]
    trimmed_header_columns: tuple[str, ...]

    @property
    def has_drift(self) -> bool:
        return bool(self.undocumented_columns or self.trimmed_header_columns)


@dataclass(frozen=True)
class PipelineResult:
    """All dataframes and metadata returned from run_pipeline()."""

    config: PipelineConfig
    schema_report: SchemaReport
    input_sha256: str
    raw_df: pd.DataFrame
    cleaned_df: pd.DataFrame
    eligible_df: pd.DataFrame
    audit_log_df: pd.DataFrame
    reconciliation_df: pd.DataFrame
    alerts_df: pd.DataFrame
    summary_df: pd.DataFrame
    enriched_df: pd.DataFrame
    sensitivity_df: pd.DataFrame
