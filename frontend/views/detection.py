"""Detection Center: dataset scan, manual prediction and model evaluation.

The model result (Isolation Forest) and the rule-based severity are always shown in
separate cards because they measure different things and can disagree. No percentage
confidence is shown: an Isolation Forest score is not a probability.
"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from backend.config import FEATURE_COLUMNS, FEATURE_LIMITS, SEVERITY_HIGH_FAILED, SEVERITY_MEDIUM_FAILED

from .. import ui
from ..analysis import (
    NUMERIC_FEATURES,
    build_profile,
    compare_with_dataset,
    explain_record,
    percentile_rank,
    severity_counts,
)
from ..api_client import ApiRequestError, ApiUnavailable
from ..common import (
    Context,
    callout,
    csv_bytes,
    get_evaluation,
    get_scan_record,
    log_event,
    page_header,
    panel,
    panel_title,
    render_html,
    render_validation_report,
    run_evaluation,
    run_scan,
    show_chart,
)
from ..explorer import explorer
from ..palette import AMBER, CYAN, EMERALD, PREDICTION_COLORS, RED, SEVERITY_COLORS, active, chart_color, rgba
from ..theme import style_plotly
from .evaluation_view import render_evaluation

TABS = ("Dataset Scan", "Manual Prediction", "Model Evaluation")
GAUGE_RANGE = 0.6

LIMITATIONS_TEXT = (
    "This model is unsupervised. It reports how unusual a record is compared with the training data. "
    "It cannot tell an attack from unusual but harmless traffic, and the score is not a probability."
)


def _model_unavailable(ctx: Context) -> None:
    if not ctx.model_ready:
        callout(
            "warn",
            "The model is not available, so predictions are disabled. "
            + str(ctx.health.get("error") or ctx.health.get("detail") or "Start the API and check the dataset path."),
        )


def _score_gauge(score: float, anomalous: bool) -> go.Figure:
    """A gauge of the anomaly score. The needle is clipped to the axis, the exact value is shown in a card."""
    shown = max(-GAUGE_RANGE, min(GAUGE_RANGE, score))
    fig = go.Figure(
        go.Indicator(
            mode="gauge",
            value=shown,
            gauge=dict(
                axis=dict(range=[-GAUGE_RANGE, GAUGE_RANGE], tickwidth=1, tickcolor=active().faint),
                bar=dict(color=chart_color(RED if anomalous else EMERALD), thickness=0.3),
                bgcolor="rgba(0,0,0,0)",
                borderwidth=0,
                steps=[dict(range=[-GAUGE_RANGE, 0], color=rgba(chart_color(RED), 0.18)), dict(range=[0, GAUGE_RANGE], color=rgba(chart_color(EMERALD), 0.16))],
                threshold=dict(line=dict(color=active().text, width=3), thickness=0.85, value=0),
            ),
        )
    )
    return fig


# ---------------------------------------------------------------------------
# Manual prediction
# ---------------------------------------------------------------------------


def _position_chart(payload: dict, data: pd.DataFrame) -> None:
    rows = [{"Feature": name, "Percentile": percentile_rank(data[name], payload[name])} for name in NUMERIC_FEATURES]
    frame = pd.DataFrame(rows)
    frame["Edge"] = ["Unusual (outer 5%)" if p <= 5 or p >= 95 else "Typical" for p in frame["Percentile"]]
    fig = px.bar(frame, x="Percentile", y="Feature", orientation="h", color="Edge",
                 color_discrete_map={"Typical": CYAN, "Unusual (outer 5%)": AMBER}, range_x=[0, 100])
    fig.add_vline(x=5, line_dash="dot", line_color=active().faint)
    fig.add_vline(x=95, line_dash="dot", line_color=active().faint)
    fig.update_layout(yaxis=dict(autorange="reversed", type="category", dtick=1), xaxis_title="Where the value sits among dataset records (percentile)", yaxis_title="")
    fig.update_traces(hovertemplate="%{y}: percentile %{x:.0f}<extra></extra>")
    show_chart(style_plotly(fig, 250), "pred_position")


def _result(ctx: Context, payload: dict, result: dict) -> None:
    detection, rule = result["detection"], result["rule_based"]
    anomalous = bool(detection["is_anomaly"])
    render_html(ui.section_label("Result"))
    left, right = st.columns(2, gap="medium")
    with left, panel("pred_model"):
        panel_title("Model output", "Isolation Forest, machine learning")
        render_html(f"<div style='margin-bottom:8px'>{ui.chip('Anomaly' if anomalous else 'Normal', 'bad' if anomalous else 'good')}</div>")
        render_html(ui.kpi_grid([ui.Kpi("Anomaly score", f"{detection['anomaly_score']:.4f}", "Below 0 is flagged. Lower is more isolated.",
                                         "bad" if anomalous else "good", icon="radar")]))
        show_chart(style_plotly(_score_gauge(float(detection["anomaly_score"]), anomalous), 170), "pred_gauge")
        st.caption("A relative score, not a probability or a confidence level.")
    with right, panel("pred_rule"):
        panel_title("Rule-based severity", "fixed threshold, not from the model")
        tone = {"High": "bad", "Medium": "warn", "Low": "good"}[rule["level"]]
        render_html(f"<div style='margin-bottom:8px'>{ui.chip(rule['level'], tone)}</div>")
        st.write(rule["reason"])
        st.caption(
            f"A fixed threshold on failed connections ({SEVERITY_HIGH_FAILED} or more is High, {SEVERITY_MEDIUM_FAILED} or more is Medium). "
            "It can disagree with the model."
        )

    data = ctx.data.frame
    profile = build_profile(data)
    if anomalous:
        reasons = explain_record(payload, profile, max_reasons=3)
        callout("warn", "Why it stands out compared with the dataset: " + " ".join(reasons))
    else:
        callout("good", "The model finds this record similar to the training data. That does not prove the traffic is harmless.")

    with panel("pred_position"):
        panel_title("How this record compares with the dataset", "percentile of each value")
        _position_chart(payload, data)

    st.dataframe(compare_with_dataset(payload, data, profile), width="stretch", hide_index=True)
    st.caption(LIMITATIONS_TEXT)


def _manual_tab(ctx: Context) -> None:
    lim = FEATURE_LIMITS
    with st.form("manual_prediction"):
        c1, c2 = st.columns(2, gap="medium")
        port = c1.number_input("Destination port", min_value=lim["port"][0], max_value=lim["port"][1], value=443, step=1)
        connections = c1.number_input("Connections", min_value=0, max_value=lim["connections"][1], value=15, step=1)
        sent = c1.number_input("Bytes sent", min_value=0, max_value=lim["bytes_sent"][1], value=4500, step=1)
        received = c2.number_input("Bytes received", min_value=0, max_value=lim["bytes_received"][1], value=8200, step=1)
        failed = c2.number_input("Failed connections", min_value=0, max_value=lim["failed_connections"][1], value=2, step=1)
        submitted = st.form_submit_button("Predict", type="primary", width="stretch", disabled=not ctx.model_ready)

    if not submitted:
        render_html(ui.empty_state("No prediction yet", "Enter the five values and press Predict to score one record.", "radar"))
        return
    values = {"port": port, "connections": connections, "bytes_sent": sent, "bytes_received": received, "failed_connections": failed}
    payload = {name: int(values[name]) for name in FEATURE_COLUMNS}
    if payload["failed_connections"] > payload["connections"]:
        callout("warn", "Failed connections is larger than connections. The record is still scored, but check the values.")
    try:
        with st.spinner("Scoring..."):
            result = ctx.client.predict(payload)
    except (ApiUnavailable, ApiRequestError) as exc:
        st.error(f"Prediction failed: {exc}")
        log_event("Manual prediction", "Detection Center", "Failed")
        return
    st.session_state["last_inference_ms"] = result.latency_ms
    log_event("Manual prediction", "Detection Center", result.data["detection"]["prediction"])
    _result(ctx, payload, result.data)
    with st.expander("Payload sent to the API"):
        st.json(payload)


# ---------------------------------------------------------------------------
# Dataset scan
# ---------------------------------------------------------------------------


def _scan_charts(scan: pd.DataFrame) -> None:
    left, right = st.columns(2, gap="medium")
    with left, panel("scan_scores"):
        panel_title("Anomaly score distribution", "every scanned record")
        fig = px.histogram(scan, x="anomaly_score", color="prediction", nbins=40, color_discrete_map=PREDICTION_COLORS)
        fig.add_vline(x=0, line_dash="dot", line_color=active().text)
        fig.update_layout(bargap=0.05, xaxis_title="Anomaly score (below 0 is flagged)", yaxis_title="Records")
        show_chart(style_plotly(fig, 250), "scan_hist")
    with right, panel("scan_severity"):
        panel_title("Rule-based severity of flagged records")
        counts = severity_counts(scan)
        frame = pd.DataFrame({"Severity": list(counts), "Records": list(counts.values())})
        fig = px.bar(frame, x="Severity", y="Records", color="Severity", color_discrete_map=SEVERITY_COLORS, text="Records")
        fig.update_layout(showlegend=False, xaxis_title="", yaxis_title="Flagged records")
        fig.update_traces(textposition="outside", cliponaxis=False, hovertemplate="%{x}: %{y:,} flagged records<extra></extra>")
        show_chart(style_plotly(fig, 250), "scan_severity_chart")


def _scan_results(ctx: Context, scan_record: dict) -> None:
    scan = scan_record["frame"]
    flagged = int(scan["is_anomaly"].sum())
    render_html(ui.kpi_grid([
        ui.Kpi("Records scanned", f"{len(scan):,}", icon="database", accent="cyan"),
        ui.Kpi("Anomaly", f"{flagged:,}", f"{flagged / len(scan):.1%} of scanned", "warn" if flagged else "good", icon="search-alert"),
        ui.Kpi("Normal", f"{len(scan) - flagged:,}", tone="good", icon="check"),
        ui.Kpi("Scan time", scan_record["scanned_at"], "Local time", icon="clock", accent="violet"),
    ]))
    contamination = (ctx.model or {}).get("contamination")
    if ctx.data.is_server_dataset and contamination:
        callout(
            "info",
            f"This is the dataset the model was trained on. With contamination {contamination:.0%}, about that share is "
            "flagged by construction, so the flag count is not a detection result.",
        )
    _scan_charts(scan)
    with panel("scan_table"):
        panel_title("Scan results", "model prediction and rule-based severity are separate columns")
        view = scan.drop(columns=["rule_reason", "is_anomaly"]).assign(anomaly_score=scan["anomaly_score"].round(4))
        explorer(
            view,
            "scan_tbl",
            search_columns=["port", "prediction", "rule_severity"],
            search_label="Search results",
            search_hint="Port, prediction or severity",
            filters={"prediction": "Prediction", "rule_severity": "Rule severity"},
            sort_columns=list(view.columns),
            default_sort="anomaly_score",
            default_descending=False,
            empty_message="No results match the search and filters.",
        )
        st.download_button("Export scan results (CSV)", csv_bytes(scan), "scan_results.csv", "text/csv", key="scan_csv", width="stretch")


def _scan_tab(ctx: Context) -> None:
    report = ctx.data.report
    render_html(ui.kpi_grid([
        ui.Kpi("Dataset", ctx.data.label, "Active data source", icon="database", accent="cyan"),
        ui.Kpi("Total records", f"{report.rows_valid:,}", f"{report.rows_rejected:,} rejected on load", icon="table", accent="emerald"),
        ui.Kpi("Label column", report.label_column or "None", "Needed to measure accuracy" if not report.label_column else "Used for evaluation only", icon="flag", accent="violet"),
    ]))
    with st.expander("Dataset validation report"):
        render_validation_report(report)
    if st.button("Run dataset scan", key="run_scan", type="primary", width="stretch", disabled=not ctx.model_ready):
        try:
            run_scan(ctx)
        except (ApiUnavailable, ApiRequestError) as exc:
            st.error(f"Scan failed: {exc}")
            log_event("Dataset scan", "Detection Center", "Failed")
        else:
            log_event(f"Dataset scan ({len(ctx.data.frame):,} records)", "Detection Center", "Completed")
            callout("good", "Scan completed.")
    scan_record = get_scan_record(ctx)
    if scan_record is not None:
        _scan_results(ctx, scan_record)
    else:
        render_html(ui.empty_state("No scan for this dataset yet", "Press Run dataset scan to score every record with the deployed model.", "radar"))


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------


def _evaluation_tab(ctx: Context) -> None:
    entry = get_evaluation(ctx)
    st.caption(
        "Checks the data and, only if the dataset has trustworthy labels, measures precision, recall and F1 on held-out rows. "
        "The deployed model is not changed."
    )
    if st.button("Evaluate model", key="run_eval", type="primary", disabled=not ctx.online):
        try:
            with st.spinner("Evaluating (several temporary models are trained)..."):
                run_evaluation(ctx)
        except (ApiUnavailable, ApiRequestError) as exc:
            st.error(f"Evaluation failed: {exc}")
            log_event("Model evaluation", "Detection Center", "Failed")
        else:
            log_event("Model evaluation", "Detection Center", "Completed")
        entry = get_evaluation(ctx)
    if entry is not None:
        render_evaluation(ctx, entry["data"], entry["evaluated_at"])
    else:
        render_html(ui.empty_state("Not evaluated yet", "Press Evaluate model to check the data and, if labels exist, the model's precision and recall.", "shield"))


def render(ctx: Context) -> None:
    page_header("Detection Center", "Scan the dataset with the deployed model, score one record by hand, or evaluate the model.")
    _model_unavailable(ctx)
    scan_tab, manual_tab, eval_tab = st.tabs(TABS)
    with scan_tab:
        _scan_tab(ctx)
    with manual_tab:
        _manual_tab(ctx)
    with eval_tab:
        _evaluation_tab(ctx)
