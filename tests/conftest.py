"""Shared pytest fixtures and synthetic CSV builders."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

CSV_HEADERS = [
    "order_id",
    "customer_id",
    "order_date",
    "shipped_at",
    "delivered_at",
    "updated_at",
    "city",
    "courier",
    "payment_status",
    "order_status",
    "promised_days",
    "order_value",
    "is_test_order",
]


def make_row(**overrides: str) -> dict[str, str]:
    """Return a valid May 2026 delivered order row with optional overrides."""
    base = {
        "order_id": "X001",
        "customer_id": "C99",
        "order_date": "01-05-26",
        "shipped_at": "02-05-26",
        "delivered_at": "04-05-26",
        "updated_at": "04-05-26",
        "city": "Mumbai",
        "courier": "ShipQuick",
        "payment_status": "Paid",
        "order_status": "Delivered",
        "promised_days": "2",
        "order_value": "1000",
        "is_test_order": "No",
    }
    base.update(overrides)
    return base


def write_csv(path: Path, rows: list[dict[str, str]], headers: list[str] | None = None) -> Path:
    """Write rows to a CSV file using the given or default headers."""
    cols = headers or CSV_HEADERS
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=cols)
        writer.writeheader()
        for row in rows:
            writer.writerow({col: row.get(col, "") for col in cols})
    return path


@pytest.fixture
def project_raw_csv() -> Path:
    """Return path to the original assignment raw CSV."""
    return Path(__file__).resolve().parent.parent / "task1_marketplace_delivery_sla_raw.csv"
