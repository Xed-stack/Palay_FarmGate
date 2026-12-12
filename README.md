# Palay FarmGate Price Volatility Forecasting

Flask dashboard for monthly Pangasinan palay farmgate prices (PSA OpenSTAT).
SARIMA forecasts prices 1–3 months ahead; GARCH(1,1) supplies conditional
volatility and the high-volatility alert.

## Run

    pip install -r requirements.txt
    python analytics.py      # rebuild data/results.json
    python report.py         # rebuild the PDF performance report
    flask --app app run      # http://127.0.0.1:5000
    python -m pytest -q

## Pages

- `/` Dashboard — history, forecast with 95% range, volatility, alert, seasonal comparison,
  and a **Download price outlook** button
- `/import` Upload a new PSA dataset and rebuild the models
- `/briefing` Download the 2-page stakeholder price outlook (default download)
- `/report` Download the 5-page technical model performance report (linked quietly at the
  bottom of the side panel)

Both PDFs are regenerated automatically when the active results are newer. The outlook contains
plain-language price guidance, a three-month table/chart, seasonal context, data provenance and
cautions; the technical report keeps evaluation metrics, diagnostics and reproducibility notes.

The labelled side panel links to every dashboard section from any page, highlights
the current section, and marks Import as active on `/import`.

## Importing a newer PSA dataset

Open **Import data** in the side panel, choose the raw PSA "Cereals: Farmgate Prices
by Geolocation, Commodity, Year and Period" CSV and submit. The series is always
**Pangasinan / Palay Other Variety**. On success the app returns to the dashboard
with a toast confirming the import; the forecasts and charts already use the new data.

Cleaning follows `Data_Prep.ipynb`: skip the title row, strip indentation dots,
melt month columns to long format, drop `Annual` columns, turn `".."` into a
missing value, parse `%Y %B`, keep the Pangasinan `Other Variety` series, and drop
unreleased months. Gaps, duplicates and non-positive prices are rejected — no
silent imputation. The cleaned series is stored in `data/palay_active.csv` with
`data/provenance.json`; delete both to return to the bundled dataset.

## Files

    app.py        Flask routes, security headers, import, navigation data
    analytics.py  SARIMA, GARCH, evaluation, result cache
    importer.py   PSA cleaning and provenance
    briefing.py   Stakeholder price outlook PDF
    report.py     Technical model performance PDF
    templates/    base, dashboard, import pages
    static/       css, charts.js, nav.js, plotly.min.js
    data/         bundled CSV, active dataset, provenance, results
    tests/        automated tests
    reports/      generated PDF

## Test fixture: non-volatile prices

`tests/fixtures/non_volatile_psa.csv` is a synthetic PSA-format dataset with 322 months
(January 2000 to October 2026) and smooth prices: monthly changes are about ₱0.12/kg
instead of the real series' much larger swings. Importing it through `/import` lets you
check that the pipeline produces small errors, ~92% interval coverage, near-constant
volatility and no dashboard alert.

**Importing a file replaces the active dataset.** Back up `data/palay_active.csv` and
`data/provenance.json` first, or delete them afterwards to fall back to the bundled CSV.

For deployment use a real server (for example `gunicorn app:app`).
