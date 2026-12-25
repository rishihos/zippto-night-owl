# Zippto Night Owl — Streamlit App (Full Project Bundle)

Pure-Python Streamlit port of the Zippto Night Owl Decision Room dashboard with plain `dashboard/data/orders.csv` (no `.gz` file required) and the complete raw/processed datasets, SQL, pipeline scripts, outputs, and PDF reports.

## Included Files
- `streamlit_app.py` — main Streamlit application
- `requirements.txt` — Python dependencies
- `.streamlit/config.toml` — theme and server configuration
- `README.md` — original dataset README
- `dashboard/data/analysis.json` — precomputed answers, experiment results, and data-quality audit
- `dashboard/data/orders.csv` — 316,981 cleaned delivered orders (plain CSV)
- `data/raw/` — all 9 raw dataset files (`orders.csv`, `customers.csv`, `stores.csv`, `riders.csv`, `experiment_assignment.csv`, `cost_rider_by_hour.csv`, `cost_sheet.json`, `DATASET_NOTES.md`, `questions.md`)
- `data/processed/` — `delivered_orders.parquet`, `refunds_clean.parquet`
- `src/` — reproducible pipeline, analysis, charts, report, and export scripts
- `sql/queries.sql` — 12 DuckDB queries
- `outputs/` — CSV/JSON analysis outputs and figures
- `report/` — `Zippto_Night_Owl_Report.pdf`, `Zippto_CFO_Memo_1page.pdf`, HTML/CSS sources

## Run Locally
```bash
pip install -r requirements.txt
streamlit run streamlit_app.py
```
