# Data Dictionary

## 1. Raw Input (`task1_marketplace_delivery_sla_raw.csv`)

13 columns total (11 documented in `CANDIDATE_TASK1_PROMPT.md`, 2 extra columns found during header check).

| Column | Type / Format | In prompt? | Notes |
|---|---|---|---|
| `order_id` | string | Yes | Order identifier; duplicates appear in raw extract (`O1002`, `O1006`) |
| `customer_id` | string | No (extra) | Ingested safely and flagged in `run_metadata.json` |
| `order_date` | date (`DD-MM-YY`) | Yes | Placement date; not used for the May delivery window |
| `shipped_at` | date (`DD-MM-YY`) | Yes | Transit start date |
| `delivered_at` | date (`DD-MM-YY`) | Yes | Transit end date and month filter column; blank when cancelled |
| `updated_at` | date (`DD-MM-YY`) | Yes | Used to keep the newest snapshot per `order_id` |
| `city` | string | Yes | Alias normalized (`Bangalore` -> `Bengaluru`) |
| `courier` | string | Yes | Casing/alias normalized (`shipquick`, `Bluedart`, `Fastbee`) |
| `payment_status` | enum | Yes | `Paid`, `Pending`, `Failed`, `Refunded` |
| `order_status` | enum | Yes | `Delivered`, `Shipped`, `In Transit`, `Pending`, `Cancelled` |
| `promised_days` | int (> 0) | Yes | SLA target in days; `O1008` has `-2` (quarantined) |
| `order_value` | float | No (extra) | Used only for operational alert context (`O1004` = 2000, `O1007` = 1) |
| `is_test_order` | bool token | Yes | `Yes`/`No`/`True`/`False` (case-insensitive) |

## 2. Generated Output Files (`outputs/`)

| File | Columns / Keys |
|---|---|
| `courier_summary.csv` | `courier`, `eligible_orders`, `on_time_orders`, `on_time_rate` (exact prompt schema; `NaN` when `eligible_orders == 0`) |
| `courier_summary_enriched.csv` | `courier`, `eligible_orders`, `on_time_orders`, `late_orders`, `on_time_rate`, `avg_transit_days`, `median_transit_days`, `avg_sla_margin_days`, `wilson_ci_low`, `wilson_ci_high`, `low_sample_warning` |
| `reconciliation.csv` | `step`, `stage`, `label`, `rows_delta`, `rows_remaining`, `order_ids` |
| `audit_log.csv` | `raw_row_id`, `order_id`, `courier`, `city`, `order_status`, `payment_status`, `delivered_at`, `updated_at`, `promised_days_raw`, `actual_transit_days`, `delivery_status`, `order_value`, `disposition`, `reason`, `superseded_by_row_id`, `dq_flags` |
| `sensitivity_analysis.csv` | `scenario_id`, `role`, `description`, `courier`, `eligible_orders`, `on_time_orders`, `on_time_rate` |
| `operational_alerts.csv` | `alert_type`, `severity`, `order_id`, `courier`, `delivered_month`, `actual_transit_days`, `promised_days`, `order_value`, `message` |
| `run_metadata.json` | `generated_at_utc`, `input_sha256`, `config` (`target_month`, `include_pending_payment`, `date_format`, `low_sample_threshold`), `row_counts` (`raw_rows`, `eligible_rows`, `removed_rows`, `operational_alerts`), `schema_report` (`raw_columns`, `missing_columns`, `undocumented_columns`, `trimmed_header_columns`) |

## 3. `disposition` Values (`audit_log.csv`)

- `eligible`: passed all checks and included in the summary table (`delivery_status` is `On Time` or `Late`).
- `excluded_exact_duplicate`: identical copy of another row (`superseded_by_row_id` points to the kept row).
- `excluded_superseded_snapshot`: older `updated_at` snapshot replaced by a newer row for the same `order_id`.
- `excluded_test_order`: `is_test_order` is `Yes`.
- `excluded_not_delivered`: `order_status != "Delivered"` or blank `delivered_at`.
- `excluded_outside_month`: valid delivered order whose `delivered_at` falls outside `--month`.
- `excluded_pending_payment`: delivered order with non-`Paid` status when `--include-pending-payment false`.
- `quarantined_missing_order_id`: blank `order_id`.
- `quarantined_unknown_enum`: unrecognized `is_test_order` token.
- `quarantined_unknown_category`: unknown/missing `courier`, `order_status`, or `payment_status`.
- `quarantined_invalid_dates`: missing or out-of-order dates (`order_date <= shipped_at <= delivered_at` violated).
- `quarantined_invalid_sla`: non-integer, missing, zero, or negative `promised_days`.

## 4. `dq_flags` Tokens (`audit_log.csv`, pipe-separated)

- Parsing/missing: `missing_order_id`, `invalid_<date_col>_date`, `missing_<field>`, `unknown_<field>`
- Normalization: `courier_case_normalized`, `courier_alias_normalized`, `city_case_normalized`, `city_alias_normalized`, `payment_status_case_normalized`, `order_status_case_normalized`
- SLA checks: `invalid_promised_days_non_numeric`, `invalid_promised_days_non_integer`, `negative_promised_days`, `zero_promised_days`, `reference_abs_sla_coerced`
- Row notes: `exact_duplicate_row`, `superseded_snapshot`, `ordered_prior_month_delivered_in_target`, `low_value_test_indicator`, `included_non_paid_delivered_order`
