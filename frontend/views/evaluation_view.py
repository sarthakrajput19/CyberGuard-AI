"""Rendering of a model evaluation returned by ``POST /model/evaluate``.

Rules this view follows: it shows a metric only if the API supplied it, it says
"undefined" instead of 0 when a metric cannot be computed, and without labels it states
that true accuracy cannot be established instead of showing any accuracy-like number.
"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from backend.dataset import CHECK_LABELS

from .. import ui
from ..api_client import ApiRequestError, ApiUnavailable
from ..common import (
    Context,
    callout,
    clear_api_caches,
    kpis,
    log_event,
    show_chart,
)
from ..palette import AMBER, EMERALD
from ..theme import style_plotly


def pct(value: float | None) -> str:
    return "undefined" if value is None else f"{value:.1%}"


def _data_quality(ev: dict) -> None:
    quality = ev["data_quality"]
    kpis(
        ui.Kpi("Rows read", f"{quality['rows_in']:,}"),
        ui.Kpi("Valid rows", f"{quality['rows_valid']:,}", tone="good" if quality["rows_valid"] else "bad"),
        ui.Kpi("Rejected rows", f"{quality['rows_rejected']:,}", tone="warn" if quality["rows_rejected"] else "neutral"),
    )
    st.dataframe(
        pd.DataFrame({"Check": [CHECK_LABELS.get(k, k) for k in quality["checks"]], "Count": list(quality["checks"].values())}),
        width="stretch",
        hide_index=True,
    )
    if quality["rejected"]:
        st.dataframe(
            pd.DataFrame({"Rejection reason": list(quality["rejected"]), "Rows": list(quality["rejected"].values())}),
            width="stretch",
            hide_index=True,
        )
    for warning in quality["warnings"]:
        callout("warn", warning)


def _distributions(ev: dict) -> None:
    frame = pd.DataFrame(ev["distributions"]).rename(
        columns={
            "feature": "Feature", "min": "Min", "p25": "25%", "median": "Median", "p75": "75%",
            "p95": "95%", "max": "Max", "mean": "Mean", "std": "Std dev", "zero_share": "Share of zeros",
        }
    )
    frame["Share of zeros"] = frame["Share of zeros"].map(lambda v: f"{v:.1%}")
    st.dataframe(frame, width="stretch", hide_index=True)
    st.caption("Byte and count columns are usually heavily skewed: compare the median with the 95% and Max columns.")
    labels = ev["labels"]
    if labels["present"] and labels["labelled_rows"]:
        st.markdown("#### Class balance")
        balance = pd.DataFrame({"Class": ["Normal", "Anomalous"], "Rows": [labels["normal"], labels["anomalous"]]})
        fig = px.bar(balance, x="Class", y="Rows", color="Class", color_discrete_map={"Normal": EMERALD, "Anomalous": AMBER})
        fig.update_layout(showlegend=False)
        show_chart(style_plotly(fig, 220), "eval_balance")
        if labels["excluded_rows"]:
            st.caption(f"{labels['excluded_rows']:,} row(s) without a usable label are excluded.")


def _stability(ev: dict) -> None:
    check = ev["unsupervised_check"]
    if not check:
        callout("info", "Fewer than 50 valid rows: too few to hold out a meaningful unseen sample.")
        return
    low, high = check["expected_range"]
    kpis(
        ui.Kpi("Expected flag rate", pct(check["expected_flag_rate"]), "The contamination setting"),
        ui.Kpi("Flag rate, training part", pct(check["train_flag_rate"]), f"{check['train_rows']:,} rows"),
        ui.Kpi(
            "Flag rate, unseen part",
            pct(check["holdout_flag_rate"]),
            f"{check['holdout_rows']:,} rows, normal range {pct(low)} to {pct(high)}",
            "good" if check["within_expected_range"] else "warn",
        ),
    )
    callout("info", check["note"])


def _apply_tuned(ctx: Context, chosen: dict) -> None:
    try:
        with st.spinner("Retraining with the tuned settings..."):
            result = ctx.client.train(contamination=chosen["contamination"], preprocessing=chosen["preprocessing"])
    except (ApiUnavailable, ApiRequestError) as exc:
        st.error(f"Retraining failed: {exc}")
        log_event("Retrain with tuned settings", "Detection Center", "Failed")
        return
    clear_api_caches()
    st.session_state.pop("scan", None)
    st.session_state.pop("evaluation", None)
    trained = result.data
    st.success(
        f"Model retrained on {trained['training_rows']:,} rows (contamination {trained['contamination']}, "
        f"preprocessing {trained.get('preprocessing', 'none')}). Earlier scan and evaluation were cleared."
    )
    log_event("Retrain with tuned settings", "Detection Center", "Completed")


def _supervised(ctx: Context, ev: dict) -> None:
    sup, labels = ev["supervised"], ev["labels"]
    if not sup:
        callout("warn", labels["reason"])
        st.markdown(
            "To enable precision, recall and F1, add a column named `label` to the CSV "
            "(`0` = normal, `1` = anomaly) with **verified** ground truth, then upload it in Traffic Explorer, under Data & Model Information."
        )
        return
    st.caption(sup["protocol"])
    split = sup["split"]
    st.caption(f"Rows: {split['train']:,} train, {split['validation']:,} validation, {split['test']:,} test.")
    for warning in sup["warnings"]:
        callout("warn", warning)

    grid = pd.DataFrame(sup["grid"])
    chosen = sup["chosen"]
    fig = px.line(
        grid, x="contamination", y="f1", color="preprocessing", markers=True,
        color_discrete_map={"none": EMERALD, "log1p": AMBER}, labels={"f1": "Validation F1", "contamination": "Contamination"},
    )
    show_chart(style_plotly(fig, 260), "eval_grid")
    st.caption(
        f"Chosen on the validation split: contamination {chosen['contamination']}, preprocessing {chosen['preprocessing']} "
        f"(validation F1 {pct(chosen['validation_f1'])})."
    )

    current, tuned = sup["test_current"], sup["test_tuned"]
    metrics = pd.DataFrame(
        {
            "Metric (anomaly = positive)": ["Contamination", "Preprocessing", "Precision", "Recall", "F1-score", "Accuracy",
                                            "Majority-class baseline accuracy", "ROC AUC", "Average precision"],
            "Current setting": [current["contamination"], current["preprocessing"], pct(current["precision"]), pct(current["recall"]),
                                pct(current["f1"]), pct(current["accuracy"]), pct(current["majority_baseline_accuracy"]),
                                pct(current["roc_auc"]), pct(current["average_precision"])],
            "Tuned on validation": [tuned["contamination"], tuned["preprocessing"], pct(tuned["precision"]), pct(tuned["recall"]),
                                    pct(tuned["f1"]), pct(tuned["accuracy"]), pct(tuned["majority_baseline_accuracy"]),
                                    pct(tuned["roc_auc"]), pct(tuned["average_precision"])],
        }
    ).astype(str)
    st.markdown("#### Held-out test results")
    st.dataframe(metrics, width="stretch", hide_index=True)
    cm = tuned["confusion_matrix"]
    st.markdown("#### Confusion matrix (tuned setting)")
    st.dataframe(
        pd.DataFrame(
            {"Predicted normal": [cm["tn"], cm["fn"]], "Predicted anomalous": [cm["fp"], cm["tp"]]},
            index=["Actually normal", "Actually anomalous"],
        ).reset_index(names="Actual"),
        width="stretch",
        hide_index=True,
    )
    st.caption("Accuracy alone is misleading when anomalies are rare: compare it with the majority-class baseline.")

    differs = (chosen["contamination"], chosen["preprocessing"]) != (current["contamination"], current["preprocessing"])
    if differs:
        gain = sup["f1_gain_over_current"]
        text = "F1 change on the test split: " + ("undefined" if gain is None else f"{gain:+.1%}") + "."
        callout("info", text + " Applying the tuned settings retrains the deployed model on the server dataset.")
        if st.button("Retrain with tuned settings", key="apply_tuned", disabled=not ctx.online):
            _apply_tuned(ctx, chosen)


SECTIONS = ("Precision and recall", "Data quality", "Distributions", "Stability check", "Limitations")


def _limitations(ev: dict) -> None:
    for text in ev["limitations"]:
        st.markdown(f"- {text}")


def render_evaluation(ctx: Context, ev: dict, evaluated_at: str) -> None:
    """Show an evaluation. Sections are chosen with a radio, not tabs or expanders.

    A radio keeps this view usable inside any container: Streamlit does not allow an expander
    inside an expander, and the Detection Center already owns the page's tabs.
    """
    labels = ev["labels"]
    callout("good" if ev["supervised"] else "warn", ev["conclusion"])
    kpis(
        ui.Kpi("Rows evaluated", f"{ev['rows']:,}", ev["source"]),
        ui.Kpi("Labelled normal", f"{labels['normal']:,}" if labels["present"] else "N/A", "From the label column"),
        ui.Kpi("Labelled anomalous", f"{labels['anomalous']:,}" if labels["present"] else "N/A", "From the label column"),
        ui.Kpi("Evaluated at", evaluated_at, "Local time"),
    )
    section = st.radio("Section", SECTIONS, horizontal=True, key="eval_section", label_visibility="collapsed")
    if section == "Data quality":
        _data_quality(ev)
    elif section == "Distributions":
        _distributions(ev)
    elif section == "Stability check":
        _stability(ev)
    elif section == "Limitations":
        _limitations(ev)
    else:
        _supervised(ctx, ev)
