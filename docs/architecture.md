# Architecture

This repo is a small, modular Python package (`src/delivery_sla/`) wrapped by a thin CLI (`run_analysis.py`). Each stage takes a DataFrame or config object in and returns data out, with file I/O kept in `ingestion.py`, `charts.py`, and `cli.py`.

```mermaid
flowchart LR
    A["Raw CSV"] --> B["ingestion.py"]
    B --> C["cleaning.py"]
    C --> D["pipeline.py"]
    D --> E["metrics.py"]
    D --> F["charts.py"]
    E --> F
    E --> G["cli.py -> outputs/"]
    F --> G
```

## Module Responsibilities

| File | Purpose |
|---|---|
| `src/delivery_sla/config.py` | Expected columns, lookup maps, tie-break ranks, default flags, and shared scenario IDs |
| `src/delivery_sla/models.py` | Frozen dataclasses: `PipelineConfig`, `SchemaReport`, `PipelineResult` |
| `src/delivery_sla/ingestion.py` | Reads CSV strictly as strings (`dtype=str`), checks headers, flags extra columns, hashes input file |
| `src/delivery_sla/cleaning.py` | Vectorized date parsing (`%d-%m-%y`), text normalization, enum/SLA checks, and `dq_flags` |
| `src/delivery_sla/pipeline.py` | Exact dedup, latest `updated_at` dedup, ordered gates, SLA math, audit log, alerts, and scenario loop |
| `src/delivery_sla/metrics.py` | `groupby()` 4-column summary, enriched transit stats, Wilson 95% CI, and sensitivity stacking |
| `src/delivery_sla/charts.py` | Shared matplotlib theme/save helpers and 4 charts exported at 300 DPI |
| `src/delivery_sla/cli.py` | `argparse` flags, logging, CSV/JSON writer, and terminal summary table |
| `run_analysis.py` | Thin root script calling `delivery_sla.cli.main()` |

## Why This Design (and What Was Skipped)

- **No database, API server, Docker, or dashboard:** the task asks for Python dataframes and at least 2 charts from a CSV extract. Keeping it to 3 runtime packages (`pandas`, `numpy`, `matplotlib`) makes it quick to review and run.
- **No ML model:** with 4 eligible deliveries, a model would only fit noise. Rule-based validation plus Wilson 95% intervals fit the sample size.
- **No hardcoded order IDs:** every check operates on column values, so the CLI works on any other month or hidden CSV with the same columns.
- **Works cleanly on larger CSVs:** cleaning and aggregations are vectorized pandas operations. Only the final unique-order classification loop walks row by row to build readable per-row audit reasons.

## Scaling Path (10k+ Monthly Deliveries)

- Move raw ingestion and dedup into SQL (Postgres/DuckDB/dbt) with `ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY updated_at DESC)`.
- Push the data checks (`promised_days > 0`, valid date order, known courier IDs) upstream as database constraints and CI checks.
- Add anomaly detection for stuck shipments and a calibrated late-delivery model (`LogisticRegression` baseline, then `LightGBM` with a time-based split).
