"""Build the model performance report from data/results.json.

Run: python report.py  ->  reports/Palay_Model_Performance_Report.pdf
"""
import io
from datetime import date
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import arch
import statsmodels
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph,
                                SimpleDocTemplate, Spacer, Table, TableStyle)

import analytics

OUT_FILE = Path(__file__).parent / "reports" / "Palay_Model_Performance_Report.pdf"
BRAND = Path(__file__).parent / "static" / "brand"
LOGO_H = BRAND / "logo-horizontal-reversed.png"
LOGO_MARK = BRAND / "logo-mark.png"

GREEN, GOLD, DARK_GOLD = "#225216", "#FECA5B", "#7A5900"
INK, MUTED, LINE, GREY, RED = "#242A22", "#5D625D", "#D9DCD7", "#8A8F8A", "#B3261E"

font_dir = Path(fm.findfont("DejaVu Sans")).parent
pdfmetrics.registerFont(TTFont("Body", str(font_dir / "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont("Bold", str(font_dir / "DejaVuSans-Bold.ttf")))
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8, "axes.edgecolor": LINE,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.color": "#ECEEEA", "axes.axisbelow": True})

S = {
    "title": ParagraphStyle("title", fontName="Bold", fontSize=21, leading=26, textColor=colors.HexColor(GREEN)),
    "sub": ParagraphStyle("sub", fontName="Body", fontSize=11, leading=15, textColor=colors.HexColor(MUTED)),
    "h1": ParagraphStyle("h1", fontName="Bold", fontSize=14, leading=18, textColor=colors.HexColor(GREEN),
                         spaceBefore=12, spaceAfter=6),
    "h2": ParagraphStyle("h2", fontName="Bold", fontSize=10.5, leading=14, textColor=colors.HexColor(INK),
                         spaceBefore=8, spaceAfter=4),
    "p": ParagraphStyle("p", fontName="Body", fontSize=9, leading=13.2, spaceAfter=6),
    "small": ParagraphStyle("small", fontName="Body", fontSize=7.5, leading=10,
                            textColor=colors.HexColor(MUTED), spaceAfter=6),
    "cell": ParagraphStyle("cell", fontName="Body", fontSize=8, leading=10.5),
    "cellb": ParagraphStyle("cellb", fontName="Bold", fontSize=8, leading=10.5),
}


def P(text, style="p"):
    return Paragraph(text, S[style])


def table(rows, widths, bold_cells=()):
    data = [[Paragraph(str(c), S["cellb" if i == 0 or (i, j) in bold_cells else "cell"])
             for j, c in enumerate(row)] for i, row in enumerate(rows)]
    t = Table(data, colWidths=widths, repeatRows=1)
    style = [("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor(LINE)),
             ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
             ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
             ("LINEBELOW", (0, 0), (-1, 0), 1, colors.HexColor(INK))]
    t.setStyle(TableStyle(style))
    return t


def figure(fig, width_cm=15.5):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=200, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    w, h = fig.get_size_inches()
    return Image(buf, width=width_cm * cm, height=width_cm * cm * h / w)


def f(x, d=2):
    return "n/a" if x is None else "{:,.{d}f}".format(x, d=d)


def pct(x):
    return "n/a" if x is None else "{:.0f}%".format(x * 100)


def month_label(text):
    return date.fromisoformat(text[:10]).strftime("%b %Y")


# ------------------------------------------------------------ figures ----
def fig_history(R):
    h = R["history"]
    dates = [date.fromisoformat(d) for d in h["dates"]]
    fig, ax = plt.subplots(figsize=(9, 2.6))
    ax.plot(dates, h["prices"], color=GREEN, lw=1.5)
    ax.axvspan(dates[-12], dates[-1], color=GOLD, alpha=0.28, lw=0)
    ax.set_ylabel("Price (PHP/kg)")
    return figure(fig, 14)


def fig_price_test(R):
    fig, axes = plt.subplots(1, 3, figsize=(9.5, 2.8), sharey=True)
    for ax, h in zip(axes, ("1", "2", "3")):
        rows = R["price_eval"][h]["rows"]
        d = [date.fromisoformat(r["date"]) for r in rows]
        ax.fill_between(d, [r["lower"] for r in rows], [r["upper"] for r in rows],
                        color=GOLD, alpha=0.25, lw=0)
        ax.plot(d, [r["actual"] for r in rows], color=INK, lw=1.6, label="Actual")
        ax.plot(d, [r["sarima"] for r in rows], color=GREEN, lw=1.4, label="SARIMA")
        ax.plot(d, [r["naive"] for r in rows], color=GREY, lw=1.2, ls="--", label="Naive")
        ax.set_title("{} month{} ahead".format(h, "" if h == "1" else "s"), fontsize=9)
        ax.tick_params(axis="x", rotation=45, labelsize=7)
    axes[0].set_ylabel("Price (PHP/kg)")
    axes[0].legend(frameon=False, fontsize=7, loc="upper left")
    fig.tight_layout()
    return figure(fig, 14)


def fig_price_bars(R):
    fig, axes = plt.subplots(1, 3, figsize=(9, 2.3))
    for ax, key, title in zip(axes, ("rmse", "mae", "mape"), ("RMSE", "MAE", "MAPE (%)")):
        x = range(3)
        ax.bar([i - 0.19 for i in x], [R["price_eval"][h]["sarima"][key] for h in "123"],
               0.38, color=GREEN, label="SARIMA")
        ax.bar([i + 0.19 for i in x], [R["price_eval"][h]["naive"][key] for h in "123"],
               0.38, color=GREY, label="Naive")
        ax.set_xticks(list(x))
        ax.set_xticklabels(["1 month", "2 months", "3 months"])
        ax.set_title(title, fontsize=9)
    axes[0].legend(frameon=False, fontsize=7)
    fig.tight_layout()
    return figure(fig, 14)


def fig_vol(R):
    v = R["dashboard_vol"]
    dates = [date.fromisoformat(d) for d in v["dates"]]
    fig, ax = plt.subplots(figsize=(9, 2.7))
    ax.plot(dates, v["values"], color=GREEN, lw=1.5, label="GARCH volatility")
    ax.axhline(v["threshold"], color=RED, lw=1.2, ls=":", label="Alert level")
    ax.set_ylabel("Volatility (PHP/kg)")
    ax.legend(frameon=False, fontsize=7, loc="upper left")
    return figure(fig, 14)


def fig_qlike(R):
    values = [R["benchmark"]["qlike"], R["vol"]["loss"]["qlike"]]
    fig, ax = plt.subplots(figsize=(4.2, 2.3))
    ax.bar(["Constant\nvariance", "GARCH(1,1)"], values, color=[GREY, GREEN], width=0.55)
    for i, v in enumerate(values):
        ax.text(i, v + 0.05, f(v, 2), ha="center", fontsize=8)
    ax.set_title("QLIKE on test months (lower is better)", fontsize=9)
    ax.set_ylim(0, max(values) * 1.15)
    return figure(fig, 8)


def price_eval_table(R):
    """SARIMA vs naive metrics for 1, 2 and 3 months ahead."""
    pe = R["price_eval"]
    rows = [["Horizon", "Model", "RMSE", "MAE", "MAPE", "95% hit"]]
    bold = set()
    for h in "123":
        for name in ("sarima", "naive"):
            m = pe[h][name]
            rows.append(["{} mo".format(h) if name == "sarima" else "",
                         "SARIMA" if name == "sarima" else "Naive",
                         f(m["rmse"], 3), f(m["mae"], 3), f(m["mape"], 2),
                         pct(pe[h]["coverage_95"]) if name == "sarima" else "-"])
        for j, key in ((2, "rmse"), (3, "mae"), (4, "mape")):
            win = len(rows) - 2 if pe[h]["sarima"][key] <= pe[h]["naive"][key] else len(rows) - 1
            bold.add((win, j))
    return table(rows, [2.2 * cm, 2.6 * cm, 2.8 * cm, 2.8 * cm, 2.8 * cm, 2.8 * cm], bold)


def page_footer(canvas, doc):
    canvas.saveState()
    canvas.setFillColor(colors.HexColor(MUTED))
    canvas.setFont("Body", 7.5)
    if doc.page > 1 and LOGO_MARK.exists():
        canvas.drawImage(str(LOGO_MARK), 2 * cm, A4[1] - 1.4 * cm,
                         width=0.55 * cm, height=0.55 * cm, mask="auto")
        canvas.drawString(2.7 * cm, A4[1] - 1.3 * cm, "Palay FarmGate | Model Performance Report")
    canvas.drawString(2 * cm, 1.1 * cm, "Decision-support information only - not guaranteed prices.")
    canvas.drawRightString(A4[0] - 2 * cm, 1.1 * cm, "Page {}".format(doc.page))
    canvas.restoreState()


def cover_banner():
    logo = Image(str(LOGO_H), width=13 * cm, height=13 * cm * 64 / 306)
    banner = Table([[logo]], colWidths=[15.5 * cm], rowHeights=[3.4 * cm])
    banner.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(GREEN)),
                                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                                ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    return banner


def build():
    R = analytics.get_results()
    c, se, pe, vol = R["checks"], R["sarima"], R["price_eval"], R["vol"]
    test_from = month_label(pe["1"]["rows"][0]["date"])
    test_to = month_label(pe["1"]["rows"][-1]["date"])
    coverage = [pe[h]["coverage_95"] for h in "123"]
    gain1 = (1 - pe["1"]["sarima"]["rmse"] / pe["1"]["naive"]["rmse"]) * 100
    gain3 = (1 - pe["3"]["sarima"]["rmse"] / pe["3"]["naive"]["rmse"]) * 100
    prices = R["history"]["prices"]
    moves = [abs(b - a) for a, b in zip(prices, prices[1:])]
    test_prices = [r["actual"] for r in pe["1"]["rows"]]
    er = R["event_rule"]

    story = [
        Spacer(1, 1.8 * cm),
        cover_banner(),
        Spacer(1, 0.9 * cm),
        P("Palay FarmGate Price Volatility Forecasting System", "title"),
        P("Model Performance Report", "sub"),
        Spacer(1, 0.6 * cm),
        table([
            ["Item", "Value"],
            ["Active dataset", R["source"]["file"]],
            ["Observation period", "{} to {}".format(c["first_month"], c["last_month"])],
            ["Observations", "{} months; {} missing; {} duplicates".format(
                c["observations"], c["missing_months"], c["duplicate_months"])],
            ["Series", "Dry palay (Other Variety), Pangasinan, PHP/kg"],
            ["Forecast horizon", "1 to 3 months ahead from the last PSA observation"],
            ["Volatility model", "GARCH(1,1) on SARIMA residuals"],
            ["Generated", date.today().strftime("%B %d, %Y")],
        ], [5 * cm, 11 * cm]),
        Spacer(1, 0.5 * cm),
        P("Forecasts, volatility estimates, and calculator results are decision-support estimates "
          "based on historical prices. They are not guaranteed prices or outcomes.", "small"),
        PageBreak(),

        P("1. Executive summary", "h1"),
        table([
            ["Finding", "Result"],
            ["Does SARIMA beat the naive baseline?",
             "Barely. RMSE is {:.1f}% {} at 1 month and {:.1f}% {} at 3 months, and 1-month MAE/MAPE "
             "are worse. Differences are too small to claim superiority.".format(
                 abs(gain1), "lower" if gain1 >= 0 else "higher",
                 abs(gain3), "lower" if gain3 >= 0 else "higher")],
            ["Are the 95% intervals reliable?",
             "No. Empirical coverage was {} to {} instead of about 95%. Use the bands as rough guides.".format(
                 pct(min(coverage)), pct(max(coverage)))],
            ["Does GARCH help?",
             "Yes. QLIKE {} beats the constant-variance benchmark {}.".format(
                 f(vol["loss"]["qlike"], 3), f(R["benchmark"]["qlike"], 3))],
            ["Are alerts reliable?",
             "Not yet. {} true alerts, {} false alarms, {} missed big moves.".format(
                 vol["alerts"]["tp"], vol["alerts"]["fp"], vol["alerts"]["fn"])],
            ["Model used in the system",
             "GARCH(1,1); forecast model is the lowest-AIC SARIMA order on training data."],
        ], [5.2 * cm, 11.8 * cm]),
        P("The test months ({} to {}) contain a swing from PHP {} to {} per kg, larger and faster than any "
          "move in training (largest one-month move PHP {} vs {}). Results must be read with that in mind.".format(
              test_from, test_to, f(min(test_prices)), f(max(test_prices)),
              f(max(moves[-12:])), f(max(moves[:-12]))), "small"),

        P("2. Data and test design", "h1"),
        table([
            ["Item", "Value"],
            ["Source", "PSA OpenSTAT farmgate prices, Pangasinan"],
            ["Period / observations", "{} to {}; {} monthly observations".format(
                c["first_month"], c["last_month"], c["observations"])],
            ["Price range", "PHP {} to {}; mean {}; std. dev. {}".format(
                f(c["min_price"]), f(c["max_price"]), f(c["mean_price"]), f(c["std_price"]))],
            ["Training / test", "{} months up to {}; 12 test months ({} to {})".format(
                c["observations"] - 12, month_label(R["history"]["dates"][-13]), test_from, test_to)],
            ["ADF p-values", "level {}; first difference {}; seasonal difference {}".format(
                f(R["adf"]["level"], 3), f(R["adf"]["first_diff"], 4), f(R["adf"]["seasonal_diff"], 3))],
        ], [5.2 * cm, 11.8 * cm]),
        P("Evaluation uses chronological holdout and rolling origins; model selection used training data only."),
        fig_history(R),
        PageBreak(),

        P("3. Methods in brief", "h1"),
        table([
            ["Technique", "Role in the system"],
            ["Naive baseline", "Repeats the last observed price at each forecast origin."],
            ["SARIMA", "d = 1; p, q in 0-2 and P, Q in 0-1 compared by AIC on training data "
                       "({} candidates); refitted at each test origin.".format(se["n_candidates"])],
            ["GARCH(1,1)", "Zero-mean model on SARIMA residuals; refitted monthly for one-step variance."],
            ["QLIKE / MSE", "Out-of-sample volatility loss vs constant-variance benchmark."],
            ["80th percentile", "High-volatility alert threshold."],
        ], [4 * cm, 12 * cm]),

        P("4. Price forecast performance", "h1"),
        P("4.1 SARIMA model chosen", "h2"),
        P("Selected: <b>SARIMA{} {}</b> (AIC {}, BIC {}). The lowest-AIC order was used; seasonal "
          "variants were fitted but did not improve AIC, so the primary model has no seasonal term.".format(
              tuple(se["order"]), tuple(se["seasonal"]), f(se["aic"], 1), f(se["bic"], 1))),
        table([["Order", "Seasonal order", "AIC", "BIC"]] + [
            [str(tuple(r["order"])), str(tuple(r["seasonal"])), f(r["aic"], 2), f(r["bic"], 2)]
            for r in se["candidates"]], [4.5 * cm, 4.5 * cm, 3.5 * cm, 3.5 * cm]),
        P("Residual checks: Ljung-Box p = {}, squared p = {}, ARCH-LM p = {}.".format(
            f(se["resid_tests"]["ljung_box_p"], 3), f(se["resid_tests"]["ljung_box_sq_p"], 3),
            f(R["arch_effect"]["arch_lm_p"], 3)), "small"),

        P("4.2 SARIMA vs naive on the test months", "h2"),
        price_eval_table(R),
        fig_price_bars(R),
        fig_price_test(R),
        PageBreak(),

        P("5. Volatility and alerts: GARCH(1,1)", "h1"),
        table([
            ["Measure", "Value", "Measure", "Value"],
            ["Converged", "Yes" if vol["converged"] else "No", "AIC / BIC",
             "{} / {}".format(f(vol["aic"], 1), f(vol["bic"], 1))],
            ["Ljung-Box p", f(vol["diagnostics"]["ljung_box_p"], 3), "Squared Ljung-Box p",
             f(vol["diagnostics"]["ljung_box_sq_p"], 3)],
            ["ARCH-LM p", f(vol["diagnostics"]["arch_lm_p"], 3), "QLIKE",
             f(vol["loss"]["qlike"], 3)],
            ["Variance MSE", f(vol["loss"]["mse_var"], 1), "Benchmark QLIKE",
             f(R["benchmark"]["qlike"], 3)],
        ], [3.6 * cm, 4.4 * cm, 4.2 * cm, 3.8 * cm]),
        P("Diagnostics above 0.05 mean no meaningful dependence remains after fitting."),
        fig_vol(R),
        fig_qlike(R),

        P("5.1 Alert performance", "h2"),
        KeepTogether([
            P("An alert fires when forecast volatility exceeds the 80th percentile of fitted training "
              "volatility. A big move is a monthly price change above PHP {} (80th percentile of training "
              "changes); {} of 12 test months qualified.".format(f(er["move_limit"], 2), er["events"])),
            table([
                ["Measure", "Value"],
                ["True alerts / false alarms / missed / quiet", "{} / {} / {} / {}".format(
                    vol["alerts"]["tp"], vol["alerts"]["fp"], vol["alerts"]["fn"], vol["alerts"]["tn"])],
                ["Precision / recall / false-alarm rate", "{} / {} / {}".format(
                    pct(vol["alerts"]["precision"]), pct(vol["alerts"]["recall"]),
                    pct(vol["alerts"]["false_alarm_rate"]))],
            ], [10 * cm, 6 * cm])]),
        P("The 2026 price jump kept volatility above the training-based level almost every test month, so "
          "alerts fired constantly. Treat them as early warnings and recalibrate the threshold.", "small"),

        P("5.2 Three-month outlook from the latest observation", "h2"),
        table([["Month", "Forecast price", "95% interval", "Expected volatility"]] + [
            [month_label(x["date"]), "PHP {}".format(f(x["price"])),
             "PHP {} - {}".format(f(x["lower"]), f(x["upper"])),
             "+/- PHP {}".format(f(x["volatility"]))] for x in R["forecast"]],
            [3.5 * cm, 4 * cm, 5 * cm, 3.5 * cm]),
        PageBreak(),

        P("6. Overall comparison", "h1"),
        table([
            ["Task", "Model", "Main result", "Verdict"],
            ["Price, 1 month", "SARIMA", "RMSE {} / MAPE {}%".format(
                f(pe["1"]["sarima"]["rmse"]), f(pe["1"]["sarima"]["mape"], 1)), "About equal to naive"],
            ["", "Naive", "RMSE {} / MAPE {}%".format(
                f(pe["1"]["naive"]["rmse"]), f(pe["1"]["naive"]["mape"], 1)), "Baseline"],
            ["Price, 3 months", "SARIMA", "RMSE {} / MAPE {}%".format(
                f(pe["3"]["sarima"]["rmse"]), f(pe["3"]["sarima"]["mape"], 1)), "About equal to naive"],
            ["Volatility", "Constant variance", "QLIKE {}".format(f(R["benchmark"]["qlike"], 2)), "Weakest"],
            ["", "GARCH(1,1)", "QLIKE {}".format(f(vol["loss"]["qlike"], 2)), "Used in dashboard"],
        ], [3.2 * cm, 3.6 * cm, 5.6 * cm, 4.6 * cm]),

        P("7. Implications for decision support", "h2"),
        P("The dashboard turns historical PSA prices into a three-month outlook, a volatility status, "
          "five-year seasonal context, and an income estimate. Present every number as an estimate: "
          "the forecast ranges were too narrow in the test period and alerts produced false alarms."),

        P("8. Limitations and recommendations", "h1"),
        P("Monthly data give few observations for volatility models; the models use prices only (no weather, "
          "policy or cost data); normal errors are assumed; PSA data are published after the reference month; "
          "and the 12-month test window contains one extreme price move. Recommended next steps: widen or "
          "calibrate prediction intervals, recalibrate the alert threshold, add exogenous data when available, "
          "and gather user feedback from farmers and agriculture offices."),

        P("9. Reproducibility", "h1"),
        P("Active dataset: {}. Rebuild results with <font face='Body'>python analytics.py</font> and this "
          "report with <font face='Body'>python report.py</font>. The dashboard's Download report button "
          "also regenerates the PDF when the results are newer. Python, pandas, statsmodels {}, arch {}, "
          "Plotly, Flask, ReportLab.".format(R["source"]["file"], statsmodels.__version__, arch.__version__)),
    ]

    OUT_FILE.parent.mkdir(exist_ok=True)
    doc = SimpleDocTemplate(str(OUT_FILE), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                            topMargin=1.9 * cm, bottomMargin=1.7 * cm,
                            title="Palay FarmGate - Model Performance Report")
    doc.build(story, onFirstPage=page_footer, onLaterPages=page_footer)
    print("Saved", OUT_FILE)


def ensure_fresh():
    """Rebuild the PDF if it is missing or older than the active results."""
    if not OUT_FILE.exists():
        build()
        return
    results_time = analytics.RESULT_FILE.stat().st_mtime if analytics.RESULT_FILE.exists() else 0
    if OUT_FILE.stat().st_mtime < results_time:
        build()


if __name__ == "__main__":
    build()
