"""
Analytics for the Palay FarmGate project.

Loads the monthly Pangasinan palay price series, fits SARIMA for 1-3 month
forecasts, fits GARCH(1,1) for conditional volatility, evaluates both on the
last 12 months, and saves every result to data/results.json.

Run `python analytics.py` to rebuild the results.
"""
import hashlib
import itertools
import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from arch import arch_model
from statsmodels.stats.diagnostic import acorr_ljungbox, het_arch
from statsmodels.tsa.stattools import adfuller
from statsmodels.tsa.statespace.sarimax import SARIMAX

warnings.filterwarnings("ignore")

BASE = Path(__file__).parent
CSV_FILE = BASE / "data" / "palay_strict_region1_pangasinan.csv"
ACTIVE_FILE = BASE / "data" / "palay_active.csv"
PROVENANCE_FILE = BASE / "data" / "provenance.json"
RESULT_FILE = BASE / "data" / "results.json"
RESULT_VERSION = 3        # bump when the results shape or modelling code changes

PROVINCE = "Pangasinan"
TEST_MONTHS = 12
HORIZONS = (1, 2, 3)
SEASON = 12
BURN_IN = 13              # first residuals are unreliable, so skip them
ALERT_PERCENT = 80


# ---------------------------------------------------------------- data ----
def series_path():
    """Return the imported CSV if present, otherwise the bundled one."""
    return ACTIVE_FILE if ACTIVE_FILE.exists() else CSV_FILE


def load_series():
    """Return the active Pangasinan monthly price series."""
    raw = pd.read_csv(series_path())
    if "Date" in raw.columns and "Price" in raw.columns and "Geolocation" not in raw.columns:
        series = pd.read_csv(series_path(), index_col="Date", parse_dates=True)["Price"].astype(float)
    else:                                   # bundled long-format PSA extract
        raw["Geolocation"] = raw["Geolocation"].str.strip(". ")
        rows = raw[raw["Geolocation"] == PROVINCE]
        rows = rows.assign(date=pd.to_datetime(rows["Period"], format="%Y %B"))
        series = rows.sort_values("date").set_index("date")["Price"].astype(float)
    series.index.name = "Date"
    series = series.sort_index()
    series.index.freq = "MS"
    return series


def data_checks(series):
    full_range = pd.date_range(series.index.min(), series.index.max(), freq="MS")
    return {
        "observations": int(len(series)),
        "first_month": series.index.min().strftime("%B %Y"),
        "last_month": series.index.max().strftime("%B %Y"),
        "missing_months": int(len(full_range.difference(series.index))),
        "duplicate_months": int(series.index.duplicated().sum()),
        "min_price": float(series.min()),
        "max_price": float(series.max()),
        "mean_price": float(series.mean()),
        "std_price": float(series.std()),
    }


def csv_hash():
    """Fingerprint of the active CSV, used to detect stale results."""
    return hashlib.sha256(series_path().read_bytes()).hexdigest()


def source_info():
    """Describe the active dataset and how it was prepared."""
    import importer
    if ACTIVE_FILE.exists():
        return importer.load_provenance() or importer.bundled_info()
    return importer.bundled_info()


# -------------------------------------------------------------- SARIMA ----
def fit_sarima(y, order, seasonal, start_params=None):
    return SARIMAX(y, order=order, seasonal_order=seasonal).fit(
        disp=False, maxiter=200, start_params=start_params)


def select_sarima(train):
    """Compare a small grid of orders by AIC on the training months only."""
    rows = []
    for p, q, P, Q in itertools.product((0, 1, 2), (0, 1, 2), (0, 1), (0, 1)):
        try:
            res = fit_sarima(train, (p, 1, q), (P, 0, Q, SEASON))
            rows.append({"order": [p, 1, q], "seasonal": [P, 0, Q, SEASON],
                         "aic": float(res.aic), "bic": float(res.bic)})
        except (ValueError, np.linalg.LinAlgError):
            pass                            # this order could not be fitted
    return sorted(rows, key=lambda r: r["aic"])


def metrics(actual, predicted):
    """RMSE, MAE and MAPE for one set of forecasts."""
    a, f = np.asarray(actual), np.asarray(predicted)
    err = a - f
    return {"rmse": float(np.sqrt(np.mean(err ** 2))),
            "mae": float(np.mean(np.abs(err))),
            "mape": float(np.mean(np.abs(err / a)) * 100)}


def rolling_price_forecasts(y, n_train, order, seasonal, start_params):
    """Refit at each test origin; score 1, 2 and 3 months ahead vs naive."""
    n = len(y)
    rows = {h: [] for h in HORIZONS}
    for k in range(n_train - max(HORIZONS), n):
        res = fit_sarima(y.iloc[:k], order, seasonal, start_params)
        fc = res.get_forecast(max(HORIZONS))
        mean, ci = fc.predicted_mean, fc.conf_int(alpha=0.05)
        for h in HORIZONS:
            target = k + h - 1
            if n_train <= target <= n - 1:
                rows[h].append({
                    "date": y.index[target].strftime("%Y-%m-%d"),
                    "actual": float(y.iloc[target]),
                    "sarima": float(mean.iloc[h - 1]),
                    "naive": float(y.iloc[k - 1]),
                    "lower": float(ci.iloc[h - 1, 0]),
                    "upper": float(ci.iloc[h - 1, 1]),
                })
    return rows


# --------------------------------------------------------------- GARCH ----
def fit_vol(errors):
    """Fit GARCH(1,1) with zero mean on the SARIMA residuals."""
    return arch_model(errors, mean="Zero", vol="GARCH", p=1, q=1).fit(
        disp="off", show_warning=False)


def residual_tests(values, lags=10, arch_lags=6):
    """Ljung-Box (plain and squared) and ARCH-LM tests, p-values only."""
    v = np.asarray(values, dtype=float)
    return {
        "ljung_box_p": float(acorr_ljungbox(v, lags=[lags])["lb_pvalue"].iloc[0]),
        "ljung_box_sq_p": float(acorr_ljungbox(v ** 2, lags=[lags])["lb_pvalue"].iloc[0]),
        "arch_lm_p": float(het_arch(v, nlags=arch_lags)[1]),
    }


def rolling_variance(errors, n_train):
    """One-month-ahead variance for every test month, refitting each month."""
    out = []
    for k in range(n_train, len(errors)):
        res = fit_vol(errors.iloc[:k])
        out.append(float(res.forecast(horizon=1, reindex=False).variance.iloc[-1, 0]))
    return np.array(out)


def variance_loss(errors, variance):
    """QLIKE (lower is better) and squared error of variance."""
    e, v = np.asarray(errors), np.asarray(variance)
    return {"qlike": float(np.mean(np.log(v) + e ** 2 / v)),
            "mse_var": float(np.mean((e ** 2 - v) ** 2))}


def alert_scores(predicted_vol, threshold, events):
    """Precision, recall and false-alarm rate for the high-volatility alert."""
    alerts = np.asarray(predicted_vol) > threshold
    events = np.asarray(events, dtype=bool)
    tp = int(np.sum(alerts & events))
    fp = int(np.sum(alerts & ~events))
    fn = int(np.sum(~alerts & events))
    tn = int(np.sum(~alerts & ~events))
    safe = lambda a, b: float(a / b) if b else None
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": safe(tp, tp + fp), "recall": safe(tp, tp + fn),
            "false_alarm_rate": safe(fp, fp + tn)}


def seasonal_average(series, date, years=5):
    """Average of the same calendar month over the previous five years."""
    values = [series[date - pd.DateOffset(years=k)]
              for k in range(1, years + 1) if date - pd.DateOffset(years=k) in series.index]
    return float(np.mean(values)) if len(values) == years else None


# ----------------------------------------------------------- everything ----
def run_all():
    y = load_series()
    n_train = len(y) - TEST_MONTHS
    train = y.iloc[:n_train]
    result = {
        "version": RESULT_VERSION,
        "csv_hash": csv_hash(),
        "source": {"file": series_path().name, "details": source_info()},
        "checks": data_checks(y),
        "adf": {"level": float(adfuller(train)[1]),
                "first_diff": float(adfuller(train.diff().dropna())[1]),
                "seasonal_diff": float(adfuller(train.diff(SEASON).dropna())[1])},
    }

    candidates = select_sarima(train)
    best = candidates[0]
    order, seasonal = tuple(best["order"]), tuple(best["seasonal"])
    train_fit = fit_sarima(train, order, seasonal)
    result["sarima"] = {
        "order": list(order), "seasonal": list(seasonal),
        "candidates": candidates[:5], "n_candidates": len(candidates),
        "aic": float(train_fit.aic), "bic": float(train_fit.bic),
        "resid_tests": residual_tests(train_fit.resid.iloc[BURN_IN:]),
    }

    roll = rolling_price_forecasts(y, n_train, order, seasonal, train_fit.params)
    result["price_eval"] = {}
    for h in HORIZONS:
        df = pd.DataFrame(roll[h])
        inside = ((df["actual"] >= df["lower"]) & (df["actual"] <= df["upper"])).mean()
        result["price_eval"][str(h)] = {
            "sarima": metrics(df["actual"], df["sarima"]),
            "naive": metrics(df["actual"], df["naive"]),
            "coverage_95": float(inside), "rows": roll[h]}

    train_resid = train_fit.resid.iloc[BURN_IN:]
    test_resid = pd.Series([r["actual"] - r["sarima"] for r in roll[1]],
                           index=y.index[n_train:])
    errors = pd.concat([train_resid, test_resid])
    n_train_e = len(train_resid)
    test_e = errors.iloc[n_train_e:].to_numpy()
    result["arch_effect"] = residual_tests(train_resid)

    move_limit = float(np.percentile(np.abs(train.diff().dropna()), ALERT_PERCENT))
    events = np.abs(y.diff().iloc[n_train:].to_numpy()) > move_limit
    result["event_rule"] = {"move_limit": move_limit, "events": int(events.sum())}

    const_var = np.full(len(test_e), float(np.var(train_resid)))
    result["benchmark"] = variance_loss(test_e, const_var)

    fit = fit_vol(train_resid)
    cond = fit.conditional_volatility
    pred_var = rolling_variance(errors, n_train_e)
    threshold = float(np.percentile(cond, ALERT_PERCENT))
    result["vol"] = {
        "converged": bool(fit.convergence_flag == 0),
        "aic": float(fit.aic), "bic": float(fit.bic),
        "diagnostics": residual_tests(fit.std_resid.dropna()),
        "loss": variance_loss(test_e, pred_var),
        "threshold": threshold,
        "alerts": alert_scores(np.sqrt(pred_var), threshold, events),
    }

    final_fit = fit_sarima(y, order, seasonal)
    fc = final_fit.get_forecast(max(HORIZONS))
    ci = fc.conf_int(alpha=0.05)
    future = pd.date_range(y.index[-1] + pd.DateOffset(months=1), periods=3, freq="MS")
    result["forecast"] = [
        {"date": d.strftime("%Y-%m-%d"), "price": float(fc.predicted_mean.iloc[i]),
         "lower": float(ci.iloc[i, 0]), "upper": float(ci.iloc[i, 1])}
        for i, d in enumerate(future)]

    final_vol = fit_vol(final_fit.resid.iloc[BURN_IN:])
    cond_vol = final_vol.conditional_volatility
    vol_forecast = final_vol.forecast(horizon=len(future), reindex=False).variance.iloc[-1]
    for i, item in enumerate(result["forecast"]):
        item["volatility"] = float(np.sqrt(max(0.0, vol_forecast.iloc[i])))
    level = float(np.percentile(cond_vol, ALERT_PERCENT))
    result["dashboard_vol"] = {
        "model": "GARCH(1,1)", "threshold": level,
        "dates": [d.strftime("%Y-%m-%d") for d in cond_vol.index],
        "values": [float(v) for v in cond_vol],
        "latest": float(cond_vol.iloc[-1]),
        "next_month": float(np.sqrt(max(0.0, vol_forecast.iloc[0]))),
        "latest_alert": bool(cond_vol.iloc[-1] > level),
        "next_alert": bool(np.sqrt(max(0.0, vol_forecast.iloc[0])) > level),
    }

    result["history"] = {"dates": [d.strftime("%Y-%m-%d") for d in y.index],
                         "prices": [float(v) for v in y]}
    recent = y.index[-24:]
    result["seasonal"] = {
        "dates": [d.strftime("%Y-%m-%d") for d in recent],
        "price": [float(y[d]) for d in recent],
        "price_avg": [seasonal_average(y, d) for d in recent],
        "vol": [float(cond_vol[d]) for d in recent],
        "vol_avg": [seasonal_average(cond_vol, d) for d in recent],
    }
    return result


def rebuild_results():
    """Recompute all models for the active dataset and save the results."""
    result = run_all()
    RESULT_FILE.write_text(json.dumps(result), encoding="utf-8")
    return result


def get_results():
    """Return saved results, or rebuild them when missing or out of date."""
    if RESULT_FILE.exists():
        try:
            saved = json.loads(RESULT_FILE.read_text(encoding="utf-8"))
            if (saved.get("version") == RESULT_VERSION
                    and saved.get("csv_hash") == csv_hash()):
                return saved
        except (ValueError, OSError):
            pass
    return rebuild_results()


if __name__ == "__main__":
    rebuild_results()
    print("Saved", RESULT_FILE)
