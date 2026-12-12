"""
Palay FarmGate Price Volatility Forecasting - Flask app.

Pages:
  /          Dashboard (history, forecast, volatility, seasonal comparison)
  /import    Upload a new PSA dataset and rebuild the models
  /briefing  Download the stakeholder price outlook PDF
  /report    Download the technical model performance PDF
JSON used by the charts:
  /api/history  /api/volatility  /api/seasonal
"""
from datetime import datetime
from pathlib import Path

from flask import Flask, jsonify, redirect, render_template, request, send_file, url_for

import analytics
import importer

app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
ALLOWED_EXTENSIONS = {".csv"}

R = analytics.get_results()          # refreshed by routes after an import


def current_results():
    """Return fresh results (an import can replace the active dataset)."""
    global R
    R = analytics.get_results()
    return R


@app.after_request
def add_security_headers(response):
    """Basic browser protections; scripts and styles only come from this site."""
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.template_filter("month")
def month(date_text):
    return datetime.strptime(date_text, "%Y-%m-%d").strftime("%b %Y")


@app.route("/")
def dashboard():
    R = current_results()
    return render_template(
        "dashboard.html", page="dashboard", checks=R["checks"], forecast=R["forecast"],
        vol=R["dashboard_vol"], latest_price=R["history"]["prices"][-1],
        seasonal=R["seasonal"], imported=bool(request.args.get("imported")))


@app.route("/import", methods=["GET", "POST"])
def upload_page():
    """Upload a PSA CSV; the series is always Pangasinan palay, Other Variety."""
    if request.method == "GET":
        return render_template("import.html", page="import", error=None,
                               source=analytics.source_info())

    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return render_template("import.html", page="import", error="Choose a PSA CSV file.",
                               source=analytics.source_info())
    if Path(upload.filename).suffix.lower() not in ALLOWED_EXTENSIONS:
        return render_template("import.html", page="import", error="Only .csv files are accepted.",
                               source=analytics.source_info())
    try:
        series, report = importer.clean_psa_csv(upload.stream)
        importer.save_dataset(series, report)
        current_results()                 # rebuild before the dashboard loads
    except (ValueError, OSError) as exc:
        app.logger.warning("Dataset import rejected: %s", exc)
        return render_template("import.html", page="import", error=str(exc),
                               source=analytics.source_info())
    return redirect(url_for("dashboard", imported=1))


@app.route("/briefing")
def download_briefing():
    """Download the short, stakeholder-friendly price outlook."""
    import briefing
    briefing.ensure_fresh()
    return send_file(briefing.OUT_FILE, as_attachment=True,
                     download_name="Palay_FarmGate_Price_Outlook.pdf",
                     mimetype="application/pdf")


@app.route("/report")
def download_report():
    """Download the technical model performance report."""
    import report
    report.ensure_fresh()
    return send_file(report.OUT_FILE, as_attachment=True,
                     download_name="Palay_Model_Performance_Report.pdf",
                     mimetype="application/pdf")


@app.route("/api/history")
def api_history():
    R = current_results()
    return jsonify(history=R["history"], forecast=R["forecast"])


@app.route("/api/volatility")
def api_volatility():
    return jsonify(current_results()["dashboard_vol"])


@app.route("/api/seasonal")
def api_seasonal():
    return jsonify(current_results()["seasonal"])


if __name__ == "__main__":
    app.run(debug=False)
