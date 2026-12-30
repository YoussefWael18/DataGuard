"""Chart builders for the DataGuard AI dashboard (Altair). Each function takes real data frames and returns a chart,
or None when there is nothing to draw, so the page can show an honest empty state instead.

Colours are fixed across the product: PASS green, WARN amber, FAIL red, the AI blue, AI and rules together green.
"""
from __future__ import annotations

import altair as alt
import pandas as pd

PASS, WARN, FAIL, AI = "#35D392", "#F5BE55", "#FF7A7A", "#58A6FF"
BLUE, NEUTRAL, MUTED, GRID, TEXT = "#58A6FF", "#7D8EA1", "#A3B1C1", "#1B2530", "#E9EFF6"
VOID = "#050709"
FONT = "Archivo, sans-serif"
# Class names are shortened on chart axes only, so they stay horizontal and readable.
SHORT_CLASS = "{COMPATIBLE: 'Comp.', INCOMPATIBLE: 'Incomp.', UNCLEAR: 'Unclear'}[datum.value] || datum.value"
DECISION_DOMAIN = ["PASS", "WARN", "FAIL"]
DECISION_RANGE = [PASS, WARN, FAIL]


def _style(chart: alt.Chart, height: int = 260) -> alt.Chart:
    return (chart.properties(height=height, background="transparent", padding={"left": 16, "top": 16, "right": 22, "bottom": 14})
            .configure_view(stroke=None, fill="transparent")
            .configure(font=FONT)
            .configure_axis(labelColor=TEXT, titleColor=MUTED, gridColor=GRID, domainColor="#3A4B5E", tickColor="#3A4B5E",
                            labelFontSize=13, titleFontSize=13, titleFontWeight="normal", labelLimit=260)
            .configure_axisX(labelAngle=0, labelOverlap=True)
            .configure_legend(labelColor=TEXT, titleColor=MUTED, labelFontSize=13, symbolType="square")
            .configure_title(color=TEXT, fontSize=16, fontWeight="bold", anchor="start")
            .configure_range(category=[PASS, WARN, FAIL, BLUE, NEUTRAL, AI]))


def decision_distribution(df: pd.DataFrame) -> alt.Chart | None:
    if df.empty or int(df["count"].sum()) == 0:
        return None
    base = alt.Chart(df).encode(
        x=alt.X("decision:N", sort=DECISION_DOMAIN, title=None),
        y=alt.Y("count:Q", title="operations", axis=alt.Axis(tickMinStep=1)),
        color=alt.Color("decision:N", scale=alt.Scale(domain=DECISION_DOMAIN, range=DECISION_RANGE), legend=None),
        tooltip=[alt.Tooltip("decision:N"), alt.Tooltip("count:Q", title="operations")])
    return _style(base.mark_bar(size=64), 240)


def activity_over_time(df: pd.DataFrame) -> alt.Chart | None:
    if df.empty:
        return None
    chart = (alt.Chart(df).mark_bar(size=26).encode(
        x=alt.X("date:N", title="run date (UTC)"),
        y=alt.Y("count:Q", title="decisions", stack=True, axis=alt.Axis(tickMinStep=1)),
        color=alt.Color("decision:N", scale=alt.Scale(domain=DECISION_DOMAIN, range=DECISION_RANGE),
                        legend=alt.Legend(title="decision", orient="top")),
        tooltip=["date:N", "decision:N", "count:Q"]))
    return _style(chart, 240)


def approach_split(df: pd.DataFrame) -> alt.Chart | None:
    if df.empty:
        return None
    chart = (alt.Chart(df).mark_bar().encode(
        y=alt.Y("approach:N", title=None),
        x=alt.X("count:Q", title="decisions", stack=True, axis=alt.Axis(tickMinStep=1)),
        color=alt.Color("decision:N", scale=alt.Scale(domain=DECISION_DOMAIN, range=DECISION_RANGE), legend=alt.Legend(orient="top", title=None)),
        tooltip=["approach:N", "decision:N", "count:Q"]))
    return _style(chart, 190)


def risk_histogram(values: pd.Series) -> alt.Chart | None:
    v = pd.to_numeric(values, errors="coerce").dropna()
    if v.empty:
        return None
    chart = (alt.Chart(pd.DataFrame({"risk": v})).mark_bar(color=AI, opacity=1).encode(
        x=alt.X("risk:Q", bin=alt.Bin(maxbins=12), title="column-name risk (raw similarity, uncalibrated)"),
        y=alt.Y("count()", title="assessments"),
        tooltip=[alt.Tooltip("count()", title="assessments")]))
    return _style(chart, 220)


def violation_breakdown(df: pd.DataFrame) -> alt.Chart | None:
    if df.empty:
        return None
    chart = (alt.Chart(df).mark_bar().encode(
        y=alt.Y("rule:N", sort="-x", title=None),
        x=alt.X("count:Q", title="times found", axis=alt.Axis(tickMinStep=1)),
        color=alt.Color("severity:N", scale=alt.Scale(domain=["WARN", "FAIL"], range=[WARN, FAIL]), legend=alt.Legend(orient="top", title=None)),
        tooltip=["rule:N", "severity:N", "count:Q"]))
    return _style(chart, max(220, 40 * len(df["rule"].unique()) + 130))


def score_gauge(p: float, t_low: float, t_high: float) -> alt.Chart:
    """Calibrated compatibility p on a 0 to 1 track with the reject, review and accept bands and a marker."""
    bands = pd.DataFrame([
        {"start": 0.0, "end": t_low, "zone": "reject (INCOMPATIBLE)", "color": FAIL},
        {"start": t_low, "end": t_high, "zone": "review (UNCLEAR)", "color": WARN},
        {"start": t_high, "end": 1.0, "zone": "accept (COMPATIBLE)", "color": PASS},
    ])
    track = alt.Chart(bands).mark_bar(height=26).encode(
        x=alt.X("start:Q", scale=alt.Scale(domain=[0, 1]), title="calibrated p(compatible)"),
        x2="end:Q",
        color=alt.Color("zone:N", scale=alt.Scale(domain=list(bands["zone"]), range=list(bands["color"])), legend=None),
        tooltip=["zone:N", alt.Tooltip("start:Q", format=".2f"), alt.Tooltip("end:Q", format=".2f")])
    marker = pd.DataFrame({"p": [min(max(float(p), 0.0), 1.0)], "label": [f"p = {p:.2f}"]})
    point = alt.Chart(marker).mark_rule(color=TEXT, strokeWidth=3).encode(x="p:Q", tooltip=["label:N"])
    text = alt.Chart(marker).mark_text(dy=-22, dx=-8 if p > 0.6 else 8, color=TEXT, fontWeight="bold", fontSize=14,
                                           align="right" if p > 0.6 else "left").encode(x="p:Q", text="label:N")
    th = pd.DataFrame({"t": [t_low, t_high], "name": [f"t_low {t_low:.2f}", f"t_high {t_high:.2f}"]})
    th_rules = alt.Chart(th).mark_rule(color=MUTED, strokeDash=[4, 3]).encode(x="t:Q", tooltip=["name:N"])
    return _style(track + point + text + th_rules, 150)


def confusion_heatmap(counts: list[list[int]], classes: list[str], *, title: str) -> alt.Chart:
    rows = []
    for i, truth in enumerate(classes):
        for j, pred in enumerate(classes):
            rows.append({"truth": truth, "predicted": pred, "count": int(counts[i][j])})
    df = pd.DataFrame(rows)
    base = alt.Chart(df).encode(
        x=alt.X("predicted:N", title="predicted", sort=classes, axis=alt.Axis(labelExpr=SHORT_CLASS, labelOverlap=False, labelFontSize=11,
                                                                                         labelAngle=0, labelAlign="center", labelFlush=False)),
        y=alt.Y("truth:N", title="true class", sort=classes, axis=alt.Axis(labelExpr=SHORT_CLASS)))
    heat = base.mark_rect(stroke=VOID, strokeWidth=3).encode(
        color=alt.Color("count:Q", scale=alt.Scale(range=["#0F1720", "#1D4E86", "#58A6FF"]), legend=None),
        tooltip=["truth:N", "predicted:N", "count:Q"])
    labels = base.mark_text(fontSize=15, fontWeight="bold").encode(
        text="count:Q", color=alt.condition(alt.datum.count > 14, alt.value(VOID), alt.value(TEXT)))
    return _style(alt.layer(heat, labels).properties(title=title), 300)


def model_comparison(df: pd.DataFrame) -> alt.Chart:
    """Accuracy and macro F1 for each approach, with the Clopper-Pearson 95% interval for accuracy."""
    long = df.melt(id_vars=["approach"], value_vars=["accuracy", "macro_f1"], var_name="metric", value_name="value")
    bars = alt.Chart(long).mark_bar().encode(
        x=alt.X("approach:N", sort=list(df["approach"]), title=None),
        xOffset="metric:N",
        y=alt.Y("value:Q", scale=alt.Scale(domain=[0, 1]), title="score (test split)"),
        color=alt.Color("metric:N", scale=alt.Scale(domain=["accuracy", "macro_f1"], range=[BLUE, NEUTRAL]),
                        legend=alt.Legend(orient="top", title=None)),
        tooltip=["approach:N", "metric:N", alt.Tooltip("value:Q", format=".3f")])
    acc = df.rename(columns={"accuracy": "value"}).assign(metric="accuracy")  # the whisker sits on the accuracy bar
    ci = alt.Chart(acc).mark_errorbar(color=TEXT, thickness=2.5, ticks=True).encode(
        x=alt.X("approach:N", sort=list(df["approach"])), xOffset="metric:N",
        y=alt.Y("ci_low:Q", title=None), y2="ci_high:Q",
        tooltip=[alt.Tooltip("ci_low:Q", format=".3f", title="95% CI low"), alt.Tooltip("ci_high:Q", format=".3f", title="95% CI high")])
    return _style(bars + ci, 330)


def tradeoff_scatter(df: pd.DataFrame) -> alt.Chart:
    """False allow rate against false deny rate for each threshold pair in the sensitivity table (test split)."""
    chart = (alt.Chart(df).mark_square(size=190, opacity=1, stroke=VOID, strokeWidth=1.5).encode(
        x=alt.X("false_allow:Q", title="false allow rate (non-compatible predicted COMPATIBLE)", scale=alt.Scale(domain=[0, 1])),
        y=alt.Y("false_deny:Q", title="false deny rate (compatible predicted otherwise)", scale=alt.Scale(domain=[0, 1])),
        color=alt.Color("macro_f1:Q", scale=alt.Scale(range=["#1D4E86", "#35D392"]), title="macro F1"),
        tooltip=[alt.Tooltip("t_low:Q", format=".2f"), alt.Tooltip("t_high:Q", format=".2f"),
                 alt.Tooltip("false_allow:Q", format=".3f"), alt.Tooltip("false_deny:Q", format=".3f"),
                 alt.Tooltip("macro_f1:Q", format=".3f")]))
    return _style(chart, 340)


def threshold_curve(df: pd.DataFrame, metric: str, title: str) -> alt.Chart:
    """One metric across t_high for the chosen t_low. Shows the trade-off without choosing a threshold."""
    chart = (alt.Chart(df).mark_line(point=alt.OverlayMarkDef(size=70, color=AI), strokeWidth=3, color=AI).encode(
        x=alt.X("t_high:Q", title="accept threshold t_high"),
        y=alt.Y(f"{metric}:Q", title=title),
        tooltip=[alt.Tooltip("t_high:Q", format=".2f"), alt.Tooltip(f"{metric}:Q", format=".3f")]))
    return _style(chart, 240)


def family_bars(df: pd.DataFrame) -> alt.Chart:
    long = df.melt(id_vars=["family", "n"], value_vars=["deterministic", "ai_only", "hybrid"], var_name="approach", value_name="accuracy")
    chart = (alt.Chart(long).mark_bar().encode(
        y=alt.Y("family:N", title=None, sort="-x"),
        x=alt.X("accuracy:Q", scale=alt.Scale(domain=[0, 1]), title="accuracy within family", axis=alt.Axis(tickCount=5)),
        yOffset="approach:N",
        color=alt.Color("approach:N", scale=alt.Scale(domain=["deterministic", "ai_only", "hybrid"], range=[NEUTRAL, AI, PASS]),
                        legend=alt.Legend(orient="top", title=None)),
        tooltip=["family:N", "approach:N", alt.Tooltip("accuracy:Q", format=".2f"), "n:Q"]))
    return _style(chart, max(260, 52 * len(df) + 110))


def reliability(df: pd.DataFrame) -> alt.Chart:
    """Mean predicted p against observed compatible rate per bin. A diagonal means good calibration on this split."""
    pts = alt.Chart(df).mark_square(size=120, color=AI, opacity=1, stroke=VOID, strokeWidth=1.5).encode(
        x=alt.X("mean_p:Q", scale=alt.Scale(domain=[0, 1]), title="mean predicted p"),
        y=alt.Y("observed_compatible_rate:Q", scale=alt.Scale(domain=[0, 1]), title="observed compatible rate"),
        size=alt.Size("n:Q", legend=None),
        tooltip=["bin:N", alt.Tooltip("mean_p:Q", format=".3f"), alt.Tooltip("observed_compatible_rate:Q", format=".3f"), "n:Q"])
    diag = alt.Chart(pd.DataFrame({"x": [0, 1], "y": [0, 1]})).mark_line(color=MUTED, strokeDash=[5, 4]).encode(x="x:Q", y="y:Q")
    return _style(pts + diag, 320)


def missing_bars(df: pd.DataFrame) -> alt.Chart | None:
    """Share of missing values per column, from the uploaded table (in memory only)."""
    if df.empty:
        return None
    chart = (alt.Chart(df).mark_bar(color=BLUE).encode(
        y=alt.Y("column:N", sort="-x", title=None),
        x=alt.X("missing_pct:Q", title="missing values (%)", scale=alt.Scale(domain=[0, 100])),
        tooltip=["column:N", alt.Tooltip("missing_pct:Q", format=".1f"), "type:N"]))
    return _style(chart, max(170, 26 * len(df) + 80))


def precision_recall(df: pd.DataFrame) -> alt.Chart:
    """Precision and recall per class for each approach. df columns: class, approach, metric, value."""
    chart = (alt.Chart(df).mark_bar().encode(
        x=alt.X("class:N", title=None, sort=["COMPATIBLE", "INCOMPATIBLE", "UNCLEAR"],
                axis=alt.Axis(labelExpr=SHORT_CLASS, labelOverlap=False)),
        xOffset="approach:N",
        y=alt.Y("value:Q", scale=alt.Scale(domain=[0, 1]), title="score"),
        color=alt.Color("approach:N", scale=alt.Scale(domain=["deterministic", "ai_only", "hybrid"], range=[NEUTRAL, AI, PASS]),
                        legend=alt.Legend(orient="top", title=None)),
        column=alt.Column("metric:N", title=None, header=alt.Header(labelColor=TEXT, labelFontSize=13)),
        tooltip=["class:N", "approach:N", "metric:N", alt.Tooltip("value:Q", format=".3f")]))
    return _style(chart, 230)
