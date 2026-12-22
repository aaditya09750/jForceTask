# Assumptions and Validation

## Judgment Calls

| Topic | Decision | Why |
|---|---|---|
| Date format | Strict `%d-%m-%y` | `29-04-26` and `15-05-26` confirm day-first dates. Default parsing flips `01-06-26` to Jan 6 instead of June 1. |
| Delivery month | Filter on `delivered_at` | The prompt asks for orders delivered in May 2026. Keeps `O1001` (placed Apr 29, delivered May 3) and excludes `O1004` (delivered Jun 1). |
| Conflicting duplicate (`O1002`) | Keep latest `updated_at` | The May 8 row shows `Paid`/`Delivered`/`ShipQuick`, replacing the stale May 7 `pending`/`shipquick` row. |
| Exact duplicate (`O1006`) | Keep one copy | Prevents double-counting `Blue Dart` (`1/1`, not `2/2`). |
| Pending payment on delivered (`O1003`) | Include by default (`--include-pending-payment true`) | FastBee delivered in 1 day against a 2-day promise; `Pending` on a delivered order is usually COD or settlement lag, not a courier miss. Paid-only view is always computed too. |
| Negative SLA (`O1008`, `-2`) | Quarantine, do not flip | Flipping `-2` to `+2` guesses intent. Leaving it unvalidated marks `2 <= -2` as `False` and unfairly penalizes FastBee. |
| Cross-month late order (`O1004`) | Exclude from May, raise `HIGH` alert | Took 26 days vs 4 promised (`order_value = 2000`). Shows up in `--month 2026-06` as `Blue Dart: 1, 0, 0.0`. |
| Undefined rate (`0/0`) | Report `NaN` (`N/A`), not `0.00` | Zero eligible orders means no data, not 0% on-time performance. |
| SLA boundary | `actual_transit_days <= promised_days` | `O1001` (`2 <= 2`) and `O1006` (`3 <= 3`) both count as `On Time`. |
| Small sample size | Show Wilson 95% CI, flag `n < 30` | Wilson stays within `[0, 1]` and behaves well at `n = 1` to `2`, where normal intervals break down. |

## Sensitivity Results (`outputs/sensitivity_analysis.csv`)

| Scenario ID | Role | ShipQuick | Blue Dart | FastBee |
|---|---|---|---|---|
| `include_pending` | Primary default | 1/2 (`0.50`) | 1/1 (`1.00`) | 1/1 (`1.00`) |
| `paid_only` | Sensitivity | 1/2 (`0.50`) | 1/1 (`1.00`) | 0/0 (`NaN`) |
| `abs_negative_sla_ref` | Reference only | 1/2 (`0.50`) | 1/1 (`1.00`) | 2/2 (`1.00`) |

## Automated Validation (18 pytest Checks)

| File | Count | What it checks |
|---|---:|---|
| `tests/test_cleaning.py` | 5 | Strict `DD-MM-YY` (`01-06-26` = June 1), bad date flagging, aliases normalized and unknown courier preserved, bad `promised_days` (`-2`, `0`, `2.5`, `inf`), extra column warning and missing column error |
| `tests/test_pipeline.py` | 5 | Full `O1001` to `O1008` audit fate + `delivery_status` labels + alerts, latest `updated_at` wins regardless of row order, deterministic tie-breaking, `<=` boundary + reversed dates + unknown courier, June filter catching `O1004` |
| `tests/test_metrics.py` | 6 | Wilson CI bounds and invalid inputs, direct `NaN` check for 0 eligible orders, Paid-only `FastBee = NaN`, 3 sensitivity scenarios, row-shuffle invariance, empty target month |
| `tests/test_cli.py` | 2 | End-to-end CLI writing all 11 files for the assignment CSV, plus running cleanly on a synthetic CSV with different order IDs |

## Known Limitations

- `updated_at` has day granularity only (no timestamp/timezone). Same-day updates fall back to `status_rank` and `payment_rank`.
- Only courier/city aliases seen in the dataset are mapped; real production traffic would need a master ID table.
- No `pytest` check currently inspects rendered PNG pixels (charts were checked manually after generation).
