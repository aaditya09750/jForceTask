"""Schema definitions, defaults, and lookup maps for the SLA pipeline."""

from __future__ import annotations

EXPECTED_COLUMNS = (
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
    "is_test_order",
)

DATE_COLUMNS = (
    "order_date",
    "shipped_at",
    "delivered_at",
    "updated_at",
)

DEFAULT_DATE_FORMAT = "%d-%m-%y"
DEFAULT_TARGET_MONTH = "2026-05"
LOW_SAMPLE_THRESHOLD = 30
WILSON_Z_95 = 1.959963984540054

# Shared IDs used across metrics, charts, and tests.
SCENARIO_INCLUDE_PENDING = "include_pending"
SCENARIO_PAID_ONLY = "paid_only"
SCENARIO_ABS_REF = "abs_negative_sla_ref"

# Unknown couriers/cities are kept as-is and quarantined instead of mapped to a default.
COURIER_ALIASES = {
    "shipquick": "ShipQuick",
    "bluedart": "Blue Dart",
    "blue dart": "Blue Dart",
    "fastbee": "FastBee",
}

CITY_ALIASES = {
    "bangalore": "Bengaluru",
    "bengaluru": "Bengaluru",
    "mumbai": "Mumbai",
    "delhi": "Delhi",
    "pune": "Pune",
    "chennai": "Chennai",
}

PAYMENT_STATUS_MAP = {
    "paid": "Paid",
    "pending": "Pending",
    "failed": "Failed",
    "refunded": "Refunded",
}

ORDER_STATUS_MAP = {
    "delivered": "Delivered",
    "shipped": "Shipped",
    "in transit": "In Transit",
    "pending": "Pending",
    "cancelled": "Cancelled",
}

BOOL_TOKEN_MAP = {
    "yes": True,
    "no": False,
    "true": True,
    "false": False,
}

# Used only when two rows for the same order_id share the exact same updated_at.
ORDER_STATUS_RANK = {
    "Delivered": 4,
    "Cancelled": 3,
    "In Transit": 2,
    "Shipped": 1,
    "Pending": 0,
}

PAYMENT_STATUS_RANK = {
    "Refunded": 3,
    "Paid": 2,
    "Pending": 1,
    "Failed": 0,
}

PRIMARY_SUMMARY_COLUMNS = (
    "courier",
    "eligible_orders",
    "on_time_orders",
    "on_time_rate",
)

DEDUP_COMPARE_COLUMNS = (
    "order_id",
    "order_date",
    "shipped_at",
    "delivered_at",
    "updated_at",
    "city",
    "courier",
    "payment_status",
    "order_status",
    "promised_days_raw",
    "is_test_order",
)
