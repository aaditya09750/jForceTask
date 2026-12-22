# Data Flow

Every row from the input CSV is accounted for from ingestion to output. Nothing is silently dropped or coerced to a default category.

```mermaid
flowchart TD
    R["1. Read CSV as str (keep_default_na=False)"] --> S["2. Check headers & log extra columns"]
    S --> C["3. Vectorized parsing + dq_flags"]
    C --> G0["Gate 0: missing order_id -> quarantine"]
    G0 --> G1["Gate 1: exact duplicates -> drop extra copies"]
    G1 --> G2["Gate 2: conflicting order_id -> keep latest updated_at"]
    G2 --> G3["Gate 3: test orders (is_test_order=Yes) -> exclude"]
    G3 --> G4["Gate 4: unknown courier/status/test flag -> quarantine"]
    G4 --> G5["Gate 5: not Delivered or blank delivered_at -> exclude"]
    G5 --> G6["Gate 6: missing/reversed dates -> quarantine"]
    G6 --> G7["Gate 7: delivered_at outside --month -> exclude (+ late alert)"]
    G7 --> G8["Gate 8: promised_days <= 0 or invalid -> quarantine (+ alert)"]
    G8 --> G9{"Gate 9: payment_status != Paid"}
    G9 -- "include_pending=true" --> OK["Eligible: compute transit & On Time/Late"]
    G9 -- "include_pending=false" --> EX["excluded_pending_payment"]
```

## Key Ordering Details

1. **String-first read (`ingestion.py`):** avoids pandas guessing date formats or stripping values before validation. Assigns a 1-indexed `_raw_row_id` so every audit entry points back to its exact CSV data row.
2. **Strict dates (`cleaning.py`):** `pd.to_datetime(..., format="%d-%m-%y", errors="coerce")` ensures `01-06-26` parses as June 1, 2026 rather than January 6.
3. **Deduplication (`pipeline.py`):**
   - Exact duplicates are collapsed first, comparing normalized business columns (including `customer_id` and `order_value` if present) and keeping the earliest `_raw_row_id`.
   - Conflicting snapshots for the same `order_id` are sorted by `updated_at` (with `NaT` first so real timestamps always win), then `status_rank`, `payment_rank`, all comparison columns, and `_raw_row_id`, keeping the last row. This stays identical even if the input rows are shuffled.
4. **SLA math (eligible rows only):**
   - `actual_transit_days = (delivered_at - shipped_at).days`
   - `sla_margin_days = promised_days - actual_transit_days`
   - `is_on_time = actual_transit_days <= promised_days`
   - `delivery_status = "On Time"` if true, else `"Late"`
5. **Conservation checks:** after classification, `pipeline.py` verifies `len(audit_log_df) == len(cleaned_df)`, matching eligible counts, unique `order_id`s in `eligible_df`, a balanced reconciliation waterfall, and `NaN` (never `0.0`) when `eligible_orders == 0`.
6. **Target-month couriers:** known couriers with non-test delivered orders in `--month` stay in the summary table even when filtered out by `--include-pending-payment false`, so `FastBee` appears as `0, 0, NaN` instead of disappearing.
7. **Sensitivity sweep:** `run_pipeline()` re-runs the same cleaning and core functions for `include_pending`, `paid_only`, and `abs_negative_sla_ref` to produce `outputs/sensitivity_analysis.csv`.
