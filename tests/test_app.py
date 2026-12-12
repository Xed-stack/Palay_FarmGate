"""Tests for the Palay FarmGate app. Run: python -m pytest -q"""
import csv
import io
import math
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import analytics  # noqa: E402
import app as app_module  # noqa: E402
import importer  # noqa: E402
from app import app  # noqa: E402


@pytest.fixture()
def client():
    return app.test_client()


def results():
    return app_module.current_results()


def bundled_only(monkeypatch, tmp_path):
    monkeypatch.setattr(analytics, "ACTIVE_FILE", tmp_path / "no-active.csv")


SAMPLE_CSV = """Cereals: Farmgate Prices by Geolocation, Commodity, Year and Period
Geolocation,Commodity,2010 January,2010 February,2010 March,2010 Annual
PHILIPPINES,Palay Fancy,..,..,..,..
....Pangasinan,Palay Fancy,..,..,..,..
....Pangasinan,Palay Other Variety,16.02,15.68,..,15.90
....Ilocos Norte,Palay Other Variety,14.00,14.10,14.20,14.15
"""


def make_psa_csv(months=60):
    dates = pd.date_range("2010-01-01", periods=months, freq="MS")
    periods = [d.strftime("%Y %B") for d in dates]
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(["Cereals: Farmgate Prices by Geolocation, Commodity, Year and Period"])
    writer.writerow(["Geolocation", "Commodity"] + periods + ["2010 Annual"])
    writer.writerow(["PHILIPPINES", "Palay Fancy"] + [".."] * len(periods) + [".."])
    writer.writerow(["....Pangasinan", "Palay Other Variety"]
                    + ["{:.2f}".format(16 + 0.02 * i + math.sin(i / 3) * 0.8 + (i % 5) * 0.05)
                       for i in range(months)] + ["18.00"])
    return buf.getvalue()


# ------------------------------------------------------------ data/importer ----
def test_bundled_data_matches_proposal(monkeypatch, tmp_path):
    bundled_only(monkeypatch, tmp_path)
    c = analytics.data_checks(analytics.load_series())
    assert (c["observations"], c["missing_months"], c["duplicate_months"]) == (199, 0, 0)
    assert (c["first_month"], c["last_month"]) == ("January 2010", "July 2026")
    assert (round(c["min_price"], 2), round(c["max_price"], 2)) == (14.17, 30.84)


def test_only_pangasinan_rows_are_used(monkeypatch, tmp_path):
    bundled_only(monkeypatch, tmp_path)
    series = analytics.load_series()
    assert series.index.is_monotonic_increasing and series.iloc[0] == 16.02


def test_clean_psa_csv_follows_notebook_steps():
    series, report = importer.clean_psa_csv(io.StringIO(SAMPLE_CSV))
    assert len(series) == 2 and list(series) == [16.02, 15.68]
    assert series.index.freqstr == "MS" and series.index[0].strftime("%Y-%m") == "2010-01"
    assert report["annual_columns_dropped"] == 1
    assert report["unreleased_months"] == ["2010-03"]
    assert "Other Variety" in report["commodity"] and len(report["sha256"]) == 64


def test_importer_rejects_bad_files():
    with pytest.raises(ValueError, match="Missing required column"):
        importer.clean_psa_csv(io.StringIO("Title\nA,B\n1,2"))
    with pytest.raises(ValueError, match="missing month"):
        importer.clean_psa_csv(io.StringIO(SAMPLE_CSV.replace("16.02,15.68,..", "16.02,..,15.68")))
    with pytest.raises(ValueError, match="Duplicate months"):
        importer.clean_psa_csv(io.StringIO(SAMPLE_CSV.replace(
            "....Ilocos Norte,Palay Other Variety,14.00,14.10,14.20,14.15",
            "....Pangasinan,Palay Other Variety,16.02,15.68,..,15.90")))
    with pytest.raises(ValueError, match="Non-positive prices"):
        importer.clean_psa_csv(io.StringIO(SAMPLE_CSV.replace("16.02,15.68,..", "0,15.68,..")))


def test_non_volatile_fixture_is_long_and_smooth():
    fixture = Path(__file__).resolve().parent / "fixtures" / "non_volatile_psa.csv"
    series, report = importer.clean_psa_csv(fixture)
    assert report["observations"] == 322
    assert (report["first_month"], report["last_month"]) == ("2000-01", "2026-10")
    assert report["missing_months"] == []
    assert series.diff().dropna().std() < 0.25       # month-to-month changes stay small


def test_save_dataset_writes_series_and_provenance(tmp_path):
    series, report = importer.clean_psa_csv(io.StringIO(SAMPLE_CSV))
    csv_path, prov_path = importer.save_dataset(series, report, data_dir=tmp_path)
    assert csv_path.exists() and prov_path.exists()
    assert pd.read_csv(csv_path, index_col="Date", parse_dates=True)["Price"].iloc[0] == 16.02
    assert "Pangasinan" in prov_path.read_text(encoding="utf-8")


# ---------------------------------------------------------------- analytics ----
def test_metrics_known_values():
    m = analytics.metrics([10, 20], [12, 18])
    assert (m["rmse"], m["mae"]) == (pytest.approx(2.0), pytest.approx(2.0))
    assert m["mape"] == pytest.approx((0.2 + 0.1) / 2 * 100)


def test_alert_scores_known_counts():
    a = analytics.alert_scores([2, 2, 0.5, 0.5], 1.0, [True, False, True, False])
    assert (a["tp"], a["fp"], a["fn"], a["tn"]) == (1, 1, 1, 1)
    assert (a["precision"], a["recall"], a["false_alarm_rate"]) == (0.5, 0.5, 0.5)


def test_seasonal_average_uses_five_prior_years():
    s = analytics.load_series()
    d = s.index[-1]
    expected = np.mean([s[d - pd.DateOffset(years=k)] for k in range(1, 6)])
    assert analytics.seasonal_average(s, d) == pytest.approx(expected)


def test_selected_sarima_has_lowest_aic_and_no_seasonality():
    candidates = results()["sarima"]["candidates"]
    assert results()["sarima"]["aic"] <= min(c["aic"] for c in candidates) + 1e-6
    assert results()["sarima"]["seasonal"][0] == 0


def test_test_set_is_last_12_months_for_every_horizon():
    expected = [d.strftime("%Y-%m-%d") for d in analytics.load_series().index[-12:]]
    for h in ("1", "2", "3"):
        assert [r["date"] for r in results()["price_eval"][h]["rows"]] == expected


def test_forecast_is_sensible():
    f = results()["forecast"]
    s = analytics.load_series()
    assert len(f) == 3
    assert f[0]["date"] == (s.index[-1] + pd.DateOffset(months=1)).strftime("%Y-%m-%d")
    assert all(x["lower"] < x["price"] < x["upper"] for x in f)
    widths = [x["upper"] - x["lower"] for x in f]
    assert widths == sorted(widths)


def test_garch_is_converged_and_beats_benchmark():
    vol = results()["vol"]
    assert vol["converged"] and vol["loss"]["qlike"] < results()["benchmark"]["qlike"]


# -------------------------------------------------------------------- pages ----
@pytest.mark.parametrize("path", ["/", "/import"])
def test_pages_load(client, path):
    r = client.get(path)
    assert r.status_code == 200 and b"Pangasinan" in r.data


def test_removed_pages_are_gone(client):
    for path in ("/compare", "/status", "/api/compare"):
        assert client.get(path).status_code == 404


def test_dashboard_has_required_features(client):
    html = client.get("/").get_data(as_text=True)
    for text in ("Latest reported price", "Forecast", "Volatility", "alert", "Seasonal comparison",
                 "95% range", "Philippine Statistics Authority", "Latest data:", "GARCH(1,1)",
                 "Palay Income Estimate Calculator"):
        assert text in html


def test_side_panel_has_labelled_links_and_marks_current_page(client):
    dash = client.get("/").get_data(as_text=True)
    for label in ("Overview", "Outlook", "Price chart", "Calculator", "Volatility",
                  "Seasonal", "Import data", "Model performance"):
        assert ">{}<".format(label) in dash
    assert 'href="/#overview" data-nav="overview" class="active"' in dash
    assert "Build status" not in dash
    assert 'data-nav="compare"' not in dash and 'data-nav="status"' not in dash
    imported = client.get("/import").get_data(as_text=True)
    assert 'href="/import" data-nav="import" class="active"' in imported
    assert 'class="rail-brand-name">Palay FarmGate<' in dash
    assert 'data-nav="import"><span class="rail-icon">⬇</span>' in dash


def test_smooth_scroll_highlight_and_kpi_hover_assets():
    root = Path(__file__).resolve().parent.parent
    static = root / "static"
    css = (static / "css" / "style.css").read_text(encoding="utf-8")
    nav_js = (static / "js" / "nav.js").read_text(encoding="utf-8")
    base = (root / "templates" / "base.html").read_text(encoding="utf-8")
    assert "scroll-behavior:smooth" in css
    assert ".section-highlight" in css and "@keyframes section-focus" in css
    assert ".metric-card:hover" in css and ".outlook-card:hover" in css
    assert "flash(" in nav_js and "hashchange" in nav_js
    assert "navLocked" in nav_js and "if (navLocked) return;" in nav_js
    assert "fonts.googleapis.com" not in base        # blocked by the CSP anyway
    assert "favicon.svg" in base


def test_brand_assets_are_installed_and_used(client):
    static = Path(__file__).resolve().parent.parent / "static"
    for name in ("favicon.svg", "brand/logo-mark.svg", "brand/logo-horizontal.svg",
                 "brand/logo-horizontal-reversed.svg"):
        path = static / name
        assert path.exists() and "<svg" in path.read_text(encoding="utf-8"), name
    base = (static.parent / "templates" / "base.html").read_text(encoding="utf-8")
    dash = client.get("/").get_data(as_text=True)
    assert "favicon.svg" in base and "brand/logo-mark.svg" in base
    assert "brand/logo-horizontal-reversed.svg" in dash


def test_dashboard_section_order_and_kpi_spacing(client):
    html = client.get("/").get_data(as_text=True)
    assert html.index('id="outlook"') < html.index('id="forecast-chart"')
    css = (Path(__file__).resolve().parent.parent / "static" / "css" / "style.css").read_text(encoding="utf-8")
    assert ".summary-grid{margin-bottom:36px}" in css
    assert ".rail nav a:not(:first-child)::before" in css


def test_import_loading_overlay_assets(client):
    root = Path(__file__).resolve().parent.parent
    html = client.get("/import").get_data(as_text=True)
    assert 'id="import-loader"' in html and 'id="import-loader-text"' in html
    assert "js/import-loader.js" in html
    js = (root / "static" / "js" / "import-loader.js").read_text(encoding="utf-8")
    css = (root / "static" / "css" / "style.css").read_text(encoding="utf-8")
    assert "Importing " in js and "textContent" in js
    assert ".import-loader" in css and "loader-spinner" in css
    assert "th{color:#9ed2b5" in css and "td{color:#dde4dd" in css  # dark-theme tables
    assert "openstat.psa.gov.ph/PXWeb/pxweb/en/DB/DB__2M__NFG/" in html
    assert 'target="_blank" rel="noopener noreferrer"' in html
    assert "No dataset yet?" in html and "Tip:" in html
    assert ".psa-button" in css and ".psa-tip" in css


def test_language_switch_covers_import_page_and_forecast_calculator(client):
    html = client.get("/import").get_data(as_text=True)
    assert 'data-lang="TL"' in html and 'data-lang="ILO"' in html
    for key in ("importTitle", "importLead", "importPsaButton", "importTip",
                "importSubmit", "importActive", "importBack"):
        assert 'data-i18n="{}"'.format(key) in html
    js = (Path(__file__).resolve().parent.parent / "static" / "js" / "i18n.js").read_text(encoding="utf-8")
    for key in ("expectedPriceFor", "expectedPrice", "likelyRange", "importTitle", "importSubmit"):
        assert js.count(key + ":") == 3          # EN, TL and ILO


# --------------------------------------------------------------------- APIs ----
@pytest.mark.parametrize("path,key", [("/api/history", "forecast"), ("/api/volatility", "values"),
                                      ("/api/seasonal", "price_avg")])
def test_api_returns_json(client, path, key):
    r = client.get(path)
    assert r.status_code == 200 and r.is_json and key in r.get_json()


def test_api_series_lengths_match(client):
    h = client.get("/api/history").get_json()["history"]
    assert len(h["dates"]) == len(h["prices"]) == results()["checks"]["observations"]
    v = client.get("/api/volatility").get_json()
    assert len(v["dates"]) == len(v["values"])


# ------------------------------------------------------------------- import ----
def patch_import_paths(monkeypatch, tmp_path):
    active = tmp_path / "palay_active.csv"
    prov = tmp_path / "provenance.json"
    result = tmp_path / "results.json"
    for module, name, value in ((analytics, "ACTIVE_FILE", active),
                                (analytics, "PROVENANCE_FILE", prov),
                                (analytics, "RESULT_FILE", result),
                                (importer, "DATA_DIR", tmp_path),
                                (importer, "ACTIVE_FILE", active),
                                (importer, "PROVENANCE_FILE", prov)):
        monkeypatch.setattr(module, name, value)
    return active, prov, result


def test_import_redirects_to_dashboard_with_toast(client, monkeypatch, tmp_path):
    active, prov, result = patch_import_paths(monkeypatch, tmp_path)
    data = {"file": (io.BytesIO(make_psa_csv().encode("utf-8")), "new_psa.csv"),
            "province": "Ilocos Norte", "commodity": "Corn"}   # ignored: filters are fixed
    response = client.post("/import", data=data, content_type="multipart/form-data")
    assert response.status_code == 302 and response.headers["Location"].endswith("/?imported=1")
    assert active.exists() and prov.exists() and result.exists()

    check = analytics.data_checks(analytics.load_series())
    assert (check["observations"], check["last_month"]) == (60, "December 2014")
    assert results()["forecast"][0]["date"] == "2015-01-01"

    page = client.get(response.headers["Location"]).get_data(as_text=True)
    assert "New PSA dataset imported" in page and 'class="toast"' in page
    assert "December 2014" in page


def test_import_rejects_wrong_file_type(client, monkeypatch, tmp_path):
    active, _, _ = patch_import_paths(monkeypatch, tmp_path)
    response = client.post("/import", data={"file": (io.BytesIO(b"x"), "notes.txt")},
                           content_type="multipart/form-data")
    assert response.status_code == 200
    assert "Only .csv files are accepted" in response.get_data(as_text=True)
    assert not active.exists()


# ------------------------------------------------------------------ security ----
def test_security_headers_on_every_response(client):
    for path in ("/", "/api/history", "/missing"):
        r = client.get(path)
        assert "script-src 'self'" in r.headers["Content-Security-Policy"]
        assert r.headers["X-Content-Type-Options"] == "nosniff"
        assert r.headers["X-Frame-Options"] == "DENY"


def test_unknown_route_is_404_and_post_is_405(client):
    assert client.get("/nothing-here").status_code == 404
    assert client.post("/").status_code == 405
    assert client.post("/api/history").status_code == 405


def test_path_traversal_and_data_files_are_blocked(client):
    for path in ("/static/../app.py", "/static/..%2fapp.py", "/data/results.json"):
        assert client.get(path).status_code in (400, 404)


def test_no_inline_scripts_in_pages(client):
    for path in ("/", "/import"):
        html = client.get(path).get_data(as_text=True)
        assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html)
        assert " onclick=" not in html


def test_debug_mode_is_off():
    assert app.debug is False


def test_report_builds_a_pdf(tmp_path, monkeypatch):
    pytest.importorskip("reportlab")
    import report
    monkeypatch.setattr(report, "OUT_FILE", tmp_path / "out.pdf")
    report.build()
    assert (tmp_path / "out.pdf").read_bytes().startswith(b"%PDF")


def test_report_download_route(client, monkeypatch, tmp_path):
    pytest.importorskip("reportlab")
    import report
    monkeypatch.setattr(report, "OUT_FILE", tmp_path / "report.pdf")
    response = client.get("/report")
    assert response.status_code == 200 and response.data.startswith(b"%PDF")
    disposition = response.headers.get("Content-Disposition", "")
    assert "attachment" in disposition and "Palay_Model_Performance_Report.pdf" in disposition
    assert (tmp_path / "report.pdf").exists()


def test_dashboard_has_report_links(client):
    html = client.get("/").get_data(as_text=True)
    assert 'class="report-button" href="/briefing"' in html
    assert "Download price outlook" in html
    assert 'class="rail-secondary" href="/report"' in html
    assert "Model performance" in html


def test_briefing_download_route(client, monkeypatch, tmp_path):
    import briefing
    monkeypatch.setattr(briefing, "OUT_FILE", tmp_path / "outlook.pdf")
    response = client.get("/briefing")
    assert response.status_code == 200 and response.data.startswith(b"%PDF")
    disposition = response.headers.get("Content-Disposition", "")
    assert "attachment" in disposition and "Palay_FarmGate_Price_Outlook.pdf" in disposition
    assert (tmp_path / "outlook.pdf").exists()
