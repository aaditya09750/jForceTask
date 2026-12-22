"""CLI end-to-end tests on the assignment CSV and a synthetic dataset."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

from tests.conftest import make_row, write_csv


def test_cli_writes_expected_outputs(project_raw_csv: Path, tmp_path: Path) -> None:
    out_dir = tmp_path / "out"
    proc = subprocess.run(
        [
            sys.executable,
            "run_analysis.py",
            "--input",
            str(project_raw_csv),
            "--month",
            "2026-05",
            "--include-pending-payment",
            "true",
            "--output-dir",
            str(out_dir),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr

    expected_files = [
        "courier_summary.csv",
        "courier_summary_enriched.csv",
        "reconciliation.csv",
        "audit_log.csv",
        "sensitivity_analysis.csv",
        "operational_alerts.csv",
        "run_metadata.json",
        "charts/01_eligibility_waterfall.png",
        "charts/02_courier_sla_with_ci.png",
        "charts/03_order_transit_vs_sla.png",
        "charts/04_data_quality_issues.png",
    ]
    for rel in expected_files:
        path = out_dir / rel
        assert path.is_file() and path.stat().st_size > 0, f"Missing or empty: {rel}"

    meta = json.loads((out_dir / "run_metadata.json").read_text(encoding="utf-8"))
    assert meta["row_counts"]["raw_rows"] == 10
    assert meta["row_counts"]["eligible_rows"] == 4


def test_cli_on_synthetic_csv(tmp_path: Path) -> None:
    hidden_csv = write_csv(
        tmp_path / "hidden.csv",
        [
            make_row(
                order_id="Z901",
                courier="ShipQuick",
                shipped_at="01-05-26",
                delivered_at="02-05-26",
                promised_days="2",
            ),
            make_row(
                order_id="Z902",
                courier="bluedart",
                shipped_at="05-05-26",
                delivered_at="10-05-26",
                promised_days="3",
            ),
            make_row(
                order_id="Z903",
                courier="FastBee",
                shipped_at="10-05-26",
                delivered_at="11-05-26",
                promised_days="1",
                payment_status="Pending",
            ),
        ],
    )
    out_dir = tmp_path / "hidden_out"
    proc = subprocess.run(
        [
            sys.executable,
            "run_analysis.py",
            "--input",
            str(hidden_csv),
            "--include-pending-payment",
            "false",
            "--skip-charts",
            "--output-dir",
            str(out_dir),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr

    summary = pd.read_csv(out_dir / "courier_summary.csv").set_index("courier")
    assert float(summary.loc["ShipQuick", "on_time_rate"]) == 1.0
    assert float(summary.loc["Blue Dart", "on_time_rate"]) == 0.0
    assert pd.isna(summary.loc["FastBee", "on_time_rate"])
