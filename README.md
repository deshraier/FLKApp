# FLKApp Portfolio Demo

This repository is a safe portfolio version of a production desktop application for format and logical control of CSV attachment files.

The original application automates a workflow around CSV import, MSSQL staging tables, SQL checks, additional Python validation, Excel review, and final CSV export. This public version keeps the application structure and simplified demo materials, but excludes production SQL, real database settings, logs, processing results, and real data.

## Tech Stack

- Python 3.11
- tkinter/ttk GUI
- pyodbc for MSSQL access
- openpyxl for Excel files
- standard `csv` module for final CSV export
- PyInstaller one-folder packaging in the production project

## What The App Demonstrates

- Reading semicolon-separated CSV as text.
- Validating CSV headers and row width.
- Loading rows into MSSQL staging tables.
- Running registered SQL checks.
- Applying additional Python validations.
- Creating an Excel FLC workbook.
- Supporting a manual review step.
- Loading the reviewed Excel workbook back.
- Updating the full FLC result.
- Exporting final CSV files.
- Showing progress and logs in a tkinter GUI.

## Safety Notice

This portfolio version does not publish:

- production SQL scripts;
- production database names or server names;
- real connection settings;
- real logs;
- real CSV/XLSX processing results;
- real personal data;
- internal reference dictionaries.

The files in `sql_examples/` are simplified demo SQL scripts created for publication.

## Project Layout

```text
app/                  Python application source code
assets/               Safe application icon
config/               Safe settings example
demo_data/            Fully fictional demo CSV
sql/registry.yaml     Demo registry pointing to safe SQL examples
sql_examples/         Anonymized SQL examples
scripts/              Portfolio safety and ZIP helper scripts
```

## Local Setup

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Create a local settings file if you want to connect to your own demo MSSQL instance:

```powershell
Copy-Item config\settings.example.yaml config\settings.local.yaml
```

Then edit `config/settings.local.yaml`.

## Running From Source

```powershell
python run_dev.py
```

Without a configured MSSQL connection, the app can still demonstrate the GUI and CSV-reading path. Full SQL execution requires your own demo database and tables matching the demo registry.

## Demo Data

`demo_data/input_demo.csv` contains fictional rows only. It uses headers `1..26` and artificial identifiers such as `0000000000000001`, `MO_DEMO_001`, and `OID_DEMO_001`.

## Building

The production project was packaged as a PyInstaller one-folder app. For this public demo, packaging can be adapted with your own safe SQL registry and local settings. Do not include `settings.local.yaml`, logs, real CSV/XLSX files, or production SQL in a public build.

## Security Check Before Publishing

Run:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\check_portfolio_safety.ps1
```

Review every match manually. The script is intentionally conservative and may report harmless placeholders.

To create a ZIP archive:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\make_portfolio_zip.ps1
```

The ZIP is created next to `portfolio_release/` as `flk_app_portfolio.zip`.

