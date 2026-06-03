# Security Notes

This folder was prepared as a safe portfolio release.

## Intentionally Excluded

- `.venv/`
- `build/`
- `dist/`
- `__pycache__/`
- `logs/`
- `*.log`
- `debug_*`
- `settings.yaml`
- `settings.local.yaml`
- real CSV files
- real XLSX files
- real FLC results
- production SQL scripts
- production PyInstaller artifacts

## SQL

Production SQL scripts are not included because they may contain internal database names, table names, reference dictionaries, or business details that should not be public.

The `sql_examples/` folder contains simplified demo SQL only.

## Settings

Only `config/settings.example.yaml` is published. It contains placeholders such as `YOUR_SQL_SERVER`, `TEMP_DB`, `YOUR_USERNAME`, and `YOUR_PASSWORD`.

Do not commit `config/settings.local.yaml` or any real credentials.

## Demo Data

`demo_data/input_demo.csv` is fully fictional. It does not contain real people, real ENP, real SNILS, real passport data, real medical organizations, real OID values, or real MPI values.

## Before GitHub Publication

1. Run `scripts/check_portfolio_safety.ps1`.
2. Review all matches manually.
3. Open the ZIP and verify that it does not contain real settings, logs, CSV/XLSX files, production SQL, or build artifacts.
4. Publish only after manual review.

