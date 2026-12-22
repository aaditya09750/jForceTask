# Reviewer Walkthrough

A 2-minute path to run the project, verify the numbers, and inspect the charts.

## 1. Run Locally

**Command Prompt (`cmd.exe`):**
```cmd
.venv\Scripts\activate.bat
python run_analysis.py
python run_analysis.py --include-pending-payment false --output-dir _check_paid
python run_analysis.py --month 2026-06 --skip-charts --output-dir _check_june
ruff check src tests run_analysis.py
ruff format --check src tests run_analysis.py
pytest -v
```

**PowerShell:**
```powershell
.\.venv\Scripts\Activate.ps1
python run_analysis.py
pytest -v
```

*(Fresh machine setup: create `.venv`, install `requirements.txt`, then run `pip install -e . --no-deps`.)*

## 2. What to Look At First

1. **`outputs/courier_summary.csv`:** exact 4 required columns (`ShipQuick 0.5`, `Blue Dart 1.0`, `FastBee 1.0`).
2. **`outputs/audit_log.csv`:** every raw row (`1` to `10`), why it stayed or dropped, plus `actual_transit_days` and `delivery_status` (`On Time` or `Late`) on eligible rows.
3. **`outputs/charts/01_eligibility_waterfall.png` to `04_data_quality_issues.png`:** why 6 of 10 rows dropped, wide Wilson 95% intervals, order-level `y = x` SLA check, and upstream data issues.
4. **`outputs/sensitivity_analysis.csv` and `operational_alerts.csv`:** `O1003` paid-only check, `O1004` June risk, and `O1008` `-2` quarantine.

## 3. Clean Up Temp Folders

```cmd
rmdir /s /q _check_paid _check_june
git checkout -- outputs/run_metadata.json
```

## 4. Likely Follow-Up Questions

- **Why keep `O1003` when `payment_status` is `Pending`?**
  FastBee delivered it in 1 day vs 2 promised. On a delivered order, `Pending` is usually COD or payment-settlement lag, not a courier failure. `--include-pending-payment false` gives the strict paid-only table where FastBee is `0/0 (NaN)`.
- **Why not train an ML model on this?**
  There are only 4 eligible rows across 3 couriers. A model would just memorize noise. Rules, clean dedup, and Wilson 95% intervals give an honest answer at this scale.
- **What happens if a hidden CSV has an unknown courier name?**
  It is kept untouched and routed to `quarantined_unknown_category` in `audit_log.csv` rather than silently merged into another courier.
- **Can I run it on a different CSV without editing code?**
  Yes. Pass `--input path\to\file.csv --month YYYY-MM --output-dir some_dir`.
