"""Build a short, stakeholder-friendly price outlook from data/results.json.

Run: python briefing.py  ->  reports/Palay_FarmGate_Price_Outlook.pdf
No model diagnostics, evaluation metrics, or code details appear in this PDF.
"""
import io
from datetime import date
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import analytics
from report import (P, table, figure, f, month_label, cover_banner, page_footer,
                    GREEN, GOLD, INK, MUTED, LINE, LOGO_MARK)
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

OUT_FILE = Path(__file__).parent / "reports" / "Palay_FarmGate_Price_Outlook.pdf"
PSA_URL = ("https://openstat.psa.gov.ph/PXWeb/pxweb/en/DB/DB__2M__NFG/"
           "?rxid=4a6c56f8-babb-4842-abfc-1e2c4dfab79e&tablelist=true")


def fig_outlook(R):
    s, fc = R["seasonal"], R["forecast"]
    dates = [date.fromisoformat(d) for d in s["dates"]]
    future = [date.fromisoformat(x["date"]) for x in fc]
    x2 = [dates[-1]] + future
    forecast = [s["price"][-1]] + [p["price"] for p in fc]
    lo = [s["price"][-1]] + [p["lower"] for p in fc]
    hi = [s["price"][-1]] + [p["upper"] for p in fc]
    fig, ax = plt.subplots(figsize=(9, 2.9))
    ax.fill_between(x2, lo, hi, color=GOLD, alpha=0.3, lw=0, label="Expected range")
    ax.plot(dates, s["price"], color=GREEN, lw=2, label="Observed price")
    ax.plot([dates[-1]] + future, forecast, color=INK, lw=1.8, ls="--", label="Forecast")
    ax.axvline(dates[-1], color=MUTED, lw=0.8, ls=":")
    ax.set_ylabel("PHP per kg")
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    fig.tight_layout()
    return figure(fig, 14)


def fig_seasonal(R):
    s = R["seasonal"]
    dates = [date.fromisoformat(d) for d in s["dates"]]
    fig, axes = plt.subplots(1, 2, figsize=(9, 2.6))
    for ax, now, avg, title in ((axes[0], s["price"], s["price_avg"], "Price"),
                                (axes[1], s["vol"], s["vol_avg"], "Volatility")):
        ax.plot(dates, avg, color=MUTED, lw=1.6, ls="--", label="5-year average")
        ax.plot(dates, now, color=GREEN, lw=1.8, label="Recent months")
        ax.set_title(title, fontsize=9)
        ax.tick_params(axis="x", rotation=45, labelsize=7)
        ax.legend(frameon=False, fontsize=7, loc="upper left")
    fig.tight_layout()
    return figure(fig, 14)


def briefing_footer(canvas, doc):
    canvas.saveState()
    canvas.setFillColor(colors.HexColor(MUTED))
    canvas.setFont("Body", 7.5)
    if doc.page > 1 and LOGO_MARK.exists():
        canvas.drawImage(str(LOGO_MARK), 2 * cm, A4[1] - 1.4 * cm,
                         width=0.55 * cm, height=0.55 * cm, mask="auto")
        canvas.drawString(2.7 * cm, A4[1] - 1.3 * cm, "Palay FarmGate | Price Outlook")
    canvas.drawString(2 * cm, 1.1 * cm, "Decision-support information only - not a guaranteed price.")
    canvas.drawRightString(A4[0] - 2 * cm, 1.1 * cm, "Page {}".format(doc.page))
    canvas.restoreState()


def build():
    R = analytics.get_results()
    c, fc, vol = R["checks"], R["forecast"], R["dashboard_vol"]
    latest = R["history"]["prices"][-1]
    status = "Unstable" if vol["latest_alert"] or vol["next_alert"] else "Stable"
    last_month = c["last_month"]
    source = R["source"]["details"]

    story = [
        cover_banner(),
        Spacer(1, 0.6 * cm),
        P("Palay FarmGate Price Outlook", "title"),
        P("Pangasinan dry palay (Other Variety) · three-month outlook", "sub"),
        P("As of {} · Source: PSA OpenSTAT · Prices in PHP per kilogram".format(last_month), "small"),

        P("At a glance", "h1"),
        table([
            ["Indicator", "Value", "What it means"],
            ["Latest reported price", "PHP {}".format(f(latest)),
             "Price received by farmers in {}".format(last_month)],
            ["Next-month outlook", "PHP {}".format(f(fc[0]["price"])),
             "Expected range PHP {} to {}".format(f(fc[0]["lower"]), f(fc[0]["upper"]))],
            ["Price volatility", "PHP {} per kg".format(f(vol["latest"])),
             "{} - above the alert level of PHP {}".format(
                 status, f(vol["threshold"])) if (vol["latest_alert"] or vol["next_alert"])
             else "{} - below the alert level of PHP {}".format(status, f(vol["threshold"]))],
            ["Expected next-month swing", "+/- PHP {}".format(f(vol["next_month"])),
             "How much the price may move from the latest level"],
        ], [4.2 * cm, 4.3 * cm, 8.5 * cm]),

        P("Three-month outlook", "h1"),
        table([["Month", "Expected price", "Likely range", "Expected volatility"]] + [
            [date.fromisoformat(x["date"]).strftime("%B %Y"),
             "PHP {}".format(f(x["price"])),
             "PHP {} to {}".format(f(x["lower"]), f(x["upper"])),
             "+/- PHP {}".format(f(x["volatility"]))] for x in fc],
            [3.8 * cm, 4 * cm, 5.2 * cm, 4 * cm]),
        fig_outlook(R),

        P("What this means for you", "h2"),
        P("Prices are expected to stay close to PHP {} per kg over the next three months. "
          "The shaded band on the chart shows the expected range, not a promise. Volatility is "
          "currently {}, so prices may change quickly; the expected next-month swing is "
          "about +/- PHP {} per kg. Use the income calculator on the dashboard with your palay "
          "weight in kilograms to estimate harvest value.".format(
              f(fc[0]["price"]), status.lower(), f(vol["next_month"]))),
        PageBreak(),

        P("Seasonal comparison", "h1"),
        P("The charts compare recent prices and volatility with the average of the same calendar "
          "month over the previous five years."),
        fig_seasonal(R),

        P("How to use this information", "h1"),
        table([
            ["User", "Practical use"],
            ["Farmers", "Compare a buyer's offer with the expected range and decide whether to sell now "
                        "or watch the next monthly update. Use the calculator to estimate harvest value."],
            ["Traders and millers", "Watch the volatility status when planning purchases; a high-volatility "
                                    "status means prices may move quickly."],
            ["Agriculture offices", "Use the outlook for extension advisories and price monitoring, and cite "
                                    "PSA OpenSTAT as the data source."],
        ], [4 * cm, 13 * cm]),

        P("About the data", "h1"),
        table([
            ["Item", "Detail"],
            ["Source", "Philippine Statistics Authority (PSA), OpenSTAT farmgate prices"],
            ["Series", "Dry palay (Other Variety), Pangasinan, PHP per kilogram"],
            ["Period covered", "{} to {} ({} monthly observations)".format(
                c["first_month"], last_month, c["observations"])],
            ["Latest PSA month", last_month],
            ["Update timing", "PSA publishes prices after the reference month, so the latest month may "
                              "lag current market conditions."],
            ["Get updated data", "PSA OpenSTAT: {}".format(PSA_URL)],
        ], [4 * cm, 13 * cm]),

        P("Important caution", "h1"),
        P("These figures are estimates based on historical prices only. Weather, policy changes, supply "
          "disruptions and other events can move prices in ways this outlook cannot anticipate. In testing, "
          "the quoted 95% ranges contained only about half to two-thirds of actual months, and volatility "
          "alerts produced false alarms. Treat every number as guidance, not a guaranteed price."),

        P("Quick glossary", "h1"),
        table([
            ["Term", "Meaning in plain language"],
            ["Forecast range", "The lower and upper prices the model considers plausible for that month."],
            ["Volatility", "How much prices have been moving recently; higher values mean faster swings."],
            ["Seasonal average", "The average price or volatility for the same month over the past five years."],
            ["Alert", "A signal that recent price movement was higher than usual."],
        ], [4 * cm, 13 * cm]),
    ]

    OUT_FILE.parent.mkdir(exist_ok=True)
    doc = SimpleDocTemplate(str(OUT_FILE), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                            topMargin=1.9 * cm, bottomMargin=1.7 * cm,
                            title="Palay FarmGate | Price Outlook")
    doc.build(story, onFirstPage=briefing_footer, onLaterPages=briefing_footer)
    print("Saved", OUT_FILE)


def ensure_fresh():
    """Rebuild the outlook if it is missing or older than the active results."""
    if not OUT_FILE.exists():
        build()
        return
    results_time = analytics.RESULT_FILE.stat().st_mtime if analytics.RESULT_FILE.exists() else 0
    if OUT_FILE.stat().st_mtime < results_time:
        build()


if __name__ == "__main__":
    build()
