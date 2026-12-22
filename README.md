<div align="center">

# Marketplace Delivery SLA Analysis (May 2026)

**Python Analytics Pipeline · Data Quality Quarantine · Wilson 95% CIs · Sensitivity Analysis**

_For orders delivered in May 2026, what is the on-time delivery rate by courier?_

<p>
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/pandas-3.1.2-150458?style=for-the-badge&logo=pandas&logoColor=white" alt="pandas 3.1.2" />
  <img src="https://img.shields.io/badge/NumPy-2.5.5-013243?style=for-the-badge&logo=numpy&logoColor=white" alt="NumPy 2.5.5" />
  <img src="https://img.shields.io/badge/Matplotlib-3.11.2-11557C?style=for-the-badge" alt="Matplotlib 3.11.2" />
  <img src="https://img.shields.io/badge/pytest-18_Passed-0A9EDC?style=for-the-badge&logo=pytest&logoColor=white" alt="pytest 18 passed" />
  <img src="https://img.shields.io/badge/Ruff-Clean-D7FF64?style=for-the-badge&logo=ruff&logoColor=0D0D0D" alt="Ruff clean" />
  <img src="https://img.shields.io/badge/GitHub_Actions-CI_Ready-2088FF?style=for-the-badge&logo=githubactions&logoColor=white" alt="GitHub Actions CI" />
</p>

<p>
  <a href="#answer">Answer</a> &nbsp;|&nbsp;
  <a href="#charts">Charts</a> &nbsp;|&nbsp;
  <a href="#what-got-dropped">Data Cleanup</a> &nbsp;|&nbsp;
  <a href="#key-decisions-and-sensitivity">Decisions &amp; Sensitivity</a> &nbsp;|&nbsp;
  <a href="#what-i-would-fix-upstream">Upstream Fixes</a> &nbsp;|&nbsp;
  <a href="#how-to-run">How to Run</a> &nbsp;|&nbsp;
  <a href="#documentation-index">Docs</a>
</p>

</div>

---

## Answer

From `outputs/courier_summary.csv` (keeping delivered orders where payment is still `Pending`, explained below):

| courier | eligible_orders | on_time_orders | on_time_rate |
|---|---:|---:|---:|
| ShipQuick | 2 | 1 | 0.50 |
| Blue Dart | 1 | 1 | 1.00 |
| FastBee | 1 | 1 | 1.00 |

**Sample-size warning:** Out of 10 raw rows, 6 were dropped during cleanup, leaving only 4 valid May deliveries (1 to 2 per courier). Wilson 95% intervals are `[9.5%, 90.6%]` for ShipQuick and `[20.7%, 100.0%]` for Blue Dart and FastBee, so I would not rank couriers or apply SLA penalties until there are at least 30 eligible orders per courier.

### Extra Metrics (`outputs/courier_summary_enriched.csv`)

| courier | eligible | on_time | late | rate | avg_transit (d) | median (d) | avg_margin (d) | Wilson 95% CI |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| ShipQuick | 2 | 1 | 1 | 0.50 | 3.0 | 3.0 | -0.5 | [0.0945, 0.9055] |
| Blue Dart | 1 | 1 | 0 | 1.00 | 3.0 | 3.0 | 0.0 | [0.2065, 1.0000] |
| FastBee | 1 | 1 | 0 | 1.00 | 1.0 | 1.0 | +1.0 | [0.2065, 1.0000] |

---

## Charts

![Row cleanup waterfall from 10 raw rows to 4 eligible orders](outputs/charts/01_eligibility_waterfall.png)

![Courier on-time rate with Wilson 95% confidence intervals](outputs/charts/02_courier_sla_with_ci.png)

![Order-level actual transit days vs promised days](outputs/charts/03_order_transit_vs_sla.png)

![Data issues found in the raw CSV](outputs/charts/04_data_quality_issues.png)

---

## What Got Dropped

Every raw row is tracked (`10 raw = 4 eligible + 6 removed`) across `outputs/reconciliation.csv` and `outputs/audit_log.csv`. The audit log also records `actual_transit_days` and `delivery_status` (`On Time` or `Late`) for eligible orders.

| Step | Stage | Change | Left | Order(s) |
|---:|---|---:|---:|---|
| 0 | Raw CSV records | +10 | 10 | |
| 1 | Exact duplicate rows | -1 | 9 | `O1006` |
| 2 | Older snapshots (superseded by `updated_at`) | -1 | 8 | `O1002` (May 7 row) |
| 3 | Test / internal orders | -1 | 7 | `O1007` (`order_value = 1`) |
| 4 | Cancelled / undelivered orders | -1 | 6 | `O1005` (blank `delivered_at`) |
| 5 | Delivered outside target month | -1 | 5 | `O1004` (delivered `2026-06-01`) |
| 6 | Invalid `promised_days` (`<= 0`) | -1 | 4 | `O1008` (`-2`) |
| 7 | Eligible delivered orders | 0 | 4 | `O1001`, `O1002`, `O1003`, `O1006` |

**Two things worth flagging to Ops (`outputs/operational_alerts.csv`):**
- **`O1004` (Blue Dart, `order_value = 2000`):** Placed May 5, shipped May 6, delivered June 1 (26 days vs 4 promised, 22 days late). It does not belong in May, so it is excluded here, and it will hit June's SLA (`python run_analysis.py --month 2026-06`).
- **`O1008` (FastBee, `order_value = 500`):** Has `promised_days = -2`. Without validation, `2 <= -2` evaluates to `False` and unfairly counts FastBee as late.

**Undocumented columns:** The CSV has 13 columns, while the prompt documents 11. `customer_id` and `order_value` are extra columns, kept safely for alert context. Input SHA-256 is logged in `outputs/run_metadata.json`.

---

## Key Decisions and Sensitivity

- **Dates (`%d-%m-%y`):** Parsed strictly as `DD-MM-YY` so `01-06-26` stays June 1 instead of flipping to Jan 6.
- **Month filter:** Uses `delivered_at`, not `order_date`. That keeps `O1001` (placed April 29, delivered May 3) and drops `O1004` (delivered June 1).
- **Duplicates:** Drops exact copies (`O1006`), then keeps the latest `updated_at` per `order_id` (`O1002` May 8 row replaces the stale May 7 `pending` row). Ties break deterministically so shuffling input rows gives the same result.
- **Name cleanup:** Maps `shipquick` -> `ShipQuick`, `Bluedart` -> `Blue Dart`, `Fastbee` -> `FastBee`, and `Bangalore` -> `Bengaluru`. Unknown names are quarantined rather than mapped to a default.
- **`O1003` (`Pending` payment + `Delivered`):** I kept `O1003` by default because the courier delivered it in 1 day against a 2-day promise, and a pending payment on a delivered order is usually COD or settlement lag. Use `--include-pending-payment false` for the paid-only view.
- **`O1008` (`promised_days = -2`):** Quarantined rather than guessed as `+2`.
- **Zero-order rates:** Reported as `NaN` (`N/A`), never `0.00`.
- **Boundary rule:** `actual_transit_days <= promised_days` is On Time, so `O1001` (`2 <= 2`) and `O1006` (`3 <= 3`) both pass.

### Sensitivity (`outputs/sensitivity_analysis.csv`)

| Scenario | ShipQuick | Blue Dart | FastBee |
|---|---|---|---|
| Include pending payment (`O1003`, default) | 1/2 (0.50) | 1/1 (1.00) | 1/1 (1.00) |
| Paid orders only | 1/2 (0.50) | 1/1 (1.00) | 0/0 (`NaN`) |
| Reference only: if `-2` were flipped via `abs()` | 1/2 (0.50) | 1/1 (1.00) | 2/2 (1.00) |

---

## What I Would Fix Upstream

1. Add DB constraints: `CHECK (promised_days > 0)` and `order_date <= shipped_at <= delivered_at`.
2. Use IDs/foreign keys for couriers and cities so free-text typos (`Bluedart`, `shipquick`, `Bangalore`) cannot happen.
3. Deduplicate update snapshots on `(order_id, updated_at)` and separate payment states (`prepaid_paid`, `cod_pending`, `cod_collected`).
4. Update the data dictionary to document `customer_id` and `order_value`.

**Why no ML here:** With 4 eligible orders, training a model would just fit noise. Deterministic rules and Wilson intervals are the right call at this size. Once volume reaches 10k+ deliveries a month, anomaly detection (to catch stuck parcels like `O1004`), late-delivery risk modeling (logistic baseline then LightGBM with a time split), and Beta-Binomial shrinkage for courier rankings would actually pay off.

---

## How to Run

```powershell
# Setup (PowerShell; in cmd.exe use .venv\Scripts\activate.bat)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e . --no-deps

# Default May 2026 run (saves CSVs, metadata, and 4 PNGs to outputs/)
python run_analysis.py

# Paid-only check or another month
python run_analysis.py --include-pending-payment false --output-dir outputs_paid_only
python run_analysis.py --month 2026-06 --output-dir outputs_june

# Lint, format check, and tests
ruff check src tests run_analysis.py
ruff format --check src tests run_analysis.py
pytest -v
```

*Verified on Python 3.14.2 with `pandas==3.1.2`, `numpy==2.5.5`, `matplotlib==3.11.2`, `pytest==9.2.0`, and `ruff==0.17.8`.*

---

## Documentation Index

| Document | Contents |
|---|---|
| [docs/architecture.md](docs/architecture.md) | Package layout, module roles, what was skipped, and scaling path |
| [docs/data-flow.md](docs/data-flow.md) | Step-by-step row flow, dedup order, gates, and conservation checks |
| [docs/data-dictionary.md](docs/data-dictionary.md) | Raw input schema, output file columns, `disposition` and `dq_flags` values |
| [docs/assumptions-and-validation.md](docs/assumptions-and-validation.md) | Judgment calls, sensitivity results, 18 pytest checks, and limitations |
| [docs/walkthrough.md](docs/walkthrough.md) | 2-minute reviewer run guide and likely follow-up Q&A |
