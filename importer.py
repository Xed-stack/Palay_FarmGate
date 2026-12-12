"""
Import a raw PSA farmgate-price CSV.

The cleaning steps are the ones used in Data_Prep.ipynb:

  * the first row is a title, so the real header starts on row two;
  * leading dots on Geolocation mark indentation and are removed;
  * the wide year/month columns are melted into one row per month;
  * "Annual" columns are not monthly observations and are dropped;
  * ".." means "not released" and becomes a missing value;
  * the period label "%Y %B" becomes a proper date;
  * only the chosen province and commodity series are kept;
  * months PSA has not released are dropped.

Nothing is imputed silently: gaps, duplicates and non-positive prices are
reported as errors so the user can decide what to do with them.
"""
import hashlib
import io
import json
from datetime import datetime
from pathlib import Path

import pandas as pd

BASE = Path(__file__).parent
DATA_DIR = BASE / "data"
ACTIVE_FILE = DATA_DIR / "palay_active.csv"
PROVENANCE_FILE = DATA_DIR / "provenance.json"
BUNDLED_FILE = DATA_DIR / "palay_strict_region1_pangasinan.csv"

REQUIRED_COLUMNS = ("Geolocation", "Commodity")
PROVINCE = "Pangasinan"          # the app only ever uses this province
COMMODITY = "Other Variety"      # and this palay series
UNITS = "PHP per kg"
CLEANING_STEPS = [
    "Skipped the title row and read every field as text.",
    "Removed leading dots and whitespace from Geolocation.",
    "Reshaped year/month columns into one row per Geolocation, Commodity and month.",
    "Dropped columns whose period label contains 'Annual'.",
    'Converted the PSA missing-value token ".." to a true missing value.',
    'Parsed period labels with the "%Y %B" format.',
    "Kept only the selected province and commodity series.",
    "Dropped months that PSA has not released yet.",
    "Checked for duplicate months, gaps and non-positive prices.",
]


def _as_bytes(source):
    """Accept a path, an uploaded stream, or raw bytes."""
    if isinstance(source, (bytes, bytearray)):
        return bytes(source)
    if hasattr(source, "read"):
        data = source.read()
        return data.encode("utf-8") if isinstance(data, str) else bytes(data)
    return Path(source).read_bytes()


def bundled_info():
    """Describe the cleaned CSV that ships with the app."""
    return {
        "file": BUNDLED_FILE.name,
        "source": "Bundled PSA extract (already filtered to Region I and Pangasinan)",
        "sha256": None,
        "imported_at": None,
        "province": "Pangasinan",
        "commodity": "Palay [Paddy] Other Variety, dry (conv. to 14% mc)",
        "units": UNITS,
        "steps": CLEANING_STEPS,
        "rows_read": None,
        "annual_columns_dropped": 0,
        "unreleased_months": [],
        "observations": 199,
        "first_month": "2010-01",
        "last_month": "2026-07",
        "missing_months": [],
        "duplicate_months": 0,
        "min_price": 14.17,
        "max_price": 30.84,
        "note": "Original dataset used to build the proposal figures. Use Import to load a newer PSA extract.",
    }


def load_provenance():
    """Return the saved import report, or None when the bundled CSV is active."""
    if PROVENANCE_FILE.exists():
        return json.loads(PROVENANCE_FILE.read_text(encoding="utf-8"))
    return None


def clean_psa_csv(source, province=PROVINCE, commodity=COMMODITY):
    """
    Clean a raw PSA 'Cereals: Farmgate Prices...' CSV.

    Returns ``(series, report)`` where series is a monthly pandas Series with
    a month-start (MS) index and report is a JSON-serialisable dict describing
    every filtering decision. Raises ValueError when the file cannot be used.
    """
    data = _as_bytes(source)
    try:
        raw = pd.read_csv(io.BytesIO(data), skiprows=1, dtype=str, encoding="utf-8-sig")
    except Exception as exc:
        raise ValueError("The file could not be read as a CSV: {}".format(exc)) from exc

    missing = [c for c in REQUIRED_COLUMNS if c not in raw.columns]
    if missing:
        raise ValueError("Missing required column(s): {}.".format(", ".join(missing)))
    month_columns = [c for c in raw.columns if c not in REQUIRED_COLUMNS]
    if not month_columns:
        raise ValueError("The CSV has no year/month price columns.")

    rows_read = int(len(raw))
    locations = int(raw["Geolocation"].nunique())
    commodities = int(raw["Commodity"].nunique())

    # Data_Prep.ipynb: remove the indentation dots used for province nesting.
    raw["Geolocation"] = raw["Geolocation"].str.lstrip(".").str.strip()

    # Wide to long, then drop the annual summaries.
    long = raw.melt(list(REQUIRED_COLUMNS), var_name="Period", value_name="Price")
    annual = long["Period"].str.contains("Annual", na=False)
    annual_columns_dropped = int(long.loc[annual, "Period"].nunique())
    long = long.loc[~annual].copy()

    # ".." means the month has not been published yet.
    long["Price"] = pd.to_numeric(long["Price"].replace("..", None), errors="coerce")
    try:
        long["Date"] = pd.to_datetime(long["Period"], format="%Y %B")
    except (ValueError, TypeError) as exc:
        raise ValueError(
            "Unexpected period label. PSA period columns should look like "
            "'2010 January' (got e.g. {!r}).".format(long["Period"].iloc[0])
        ) from exc

    pick = (long["Geolocation"] == province) & long["Commodity"].str.contains(
        commodity, case=False, na=False
    )
    slots = long.loc[pick].sort_values("Date")
    if slots.empty:
        raise ValueError(
            "No rows match province {!r} and commodity containing {!r}.".format(
                province, commodity)
        )

    unreleased = slots.loc[slots["Price"].isna(), "Date"]
    unreleased_months = sorted(d.strftime("%Y-%m") for d in unreleased)
    series = slots.dropna(subset=["Price"]).set_index("Date")["Price"].astype(float)
    series = series.sort_index()
    series.index.name = "Date"

    if series.index.duplicated().any():
        dupes = series.index[series.index.duplicated()].strftime("%Y-%m").tolist()
        raise ValueError("Duplicate months in the selected series: {}.".format(", ".join(dupes)))
    if (series <= 0).any():
        bad = series.index[series <= 0].strftime("%Y-%m").tolist()
        raise ValueError("Non-positive prices found in: {}.".format(", ".join(bad)))

    full_range = pd.date_range(series.index.min(), series.index.max(), freq="MS")
    gaps = full_range.difference(series.index)
    if len(gaps):
        raise ValueError(
            "The selected series has {} missing month(s): {}. Fill them in the "
            "source file before importing; no imputation is applied.".format(
                len(gaps), ", ".join(d.strftime("%Y-%m") for d in gaps))
        )
    series.index.freq = "MS"

    report = {
        "file": "uploaded CSV",
        "source": "PSA OpenSTAT farmgate prices, uploaded file",
        "sha256": hashlib.sha256(data).hexdigest(),
        "imported_at": datetime.now().isoformat(timespec="seconds"),
        "province": province,
        "commodity": str(slots["Commodity"].iloc[0]),
        "units": UNITS,
        "steps": CLEANING_STEPS,
        "rows_read": rows_read,
        "locations_in_file": locations,
        "commodities_in_file": commodities,
        "annual_columns_dropped": annual_columns_dropped,
        "unreleased_months": unreleased_months,
        "observations": int(len(series)),
        "first_month": series.index.min().strftime("%Y-%m"),
        "last_month": series.index.max().strftime("%Y-%m"),
        "missing_months": [],
        "duplicate_months": 0,
        "min_price": float(series.min()),
        "max_price": float(series.max()),
        "note": "Cleaned from a raw PSA CSV with the Data_Prep.ipynb steps.",
    }
    return series, report


def save_dataset(series, report, data_dir=None):
    """Atomically store the cleaned series and its provenance report."""
    directory = Path(data_dir) if data_dir else DATA_DIR
    directory.mkdir(parents=True, exist_ok=True)
    csv_target = directory / ACTIVE_FILE.name
    provenance_target = directory / PROVENANCE_FILE.name
    report = dict(report)
    report["file"] = csv_target.name

    csv_tmp = directory / (ACTIVE_FILE.name + ".tmp")
    provenance_tmp = directory / (PROVENANCE_FILE.name + ".tmp")
    series.to_csv(csv_tmp, encoding="utf-8")
    provenance_tmp.write_text(json.dumps(report, indent=2), encoding="utf-8")
    csv_tmp.replace(csv_target)
    provenance_tmp.replace(provenance_target)
    return csv_target, provenance_target
