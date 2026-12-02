"""Traffic Explorer: the dataset the model works on, plus Data & Model Information.

Everything here describes the loaded CSV file (records of past traffic), not live measurements.
The CSV upload lives in the Data & Model Information tab, so the sidebar stays a clean navigation.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from backend.config import FEATURE_COLUMNS, FEATURE_LIMITS, Settings
from backend.features import PREPROCESSING_MODES

from .. import ui
from ..analysis import KNOWN_PORTS, NUMERIC_FEATURES, filter_traffic, format_bytes, format_utc, port_label
from ..common import (
    MAX_UPLOAD_BYTES,
    PLOT_LIMIT,
    Context,
    callout,
    csv_bytes,
    get_evaluation,
    get_scan,
    log_event,
    page_header,
    panel,
    panel_title,
    remove_upload,
    render_html,
    render_validation_report,
    show_chart,
    store_upload,
    stored_upload,
)
from ..explorer import explorer
from ..palette import CYAN, EMERALD, PREDICTION_COLORS, VIOLET
from ..theme import bar_height, style_plotly
from .web_import import web_import_controls

TABS = ("Explore Traffic", "Data & Model Information")

EXPLANATION = (
    "The CSV is a table of network records. Each row describes traffic to one destination port: how many connections, "
    "how many failed, and how many bytes were sent and received. The model learns what typical rows look like from the server CSV. "
    "Uploading another CSV lets you explore it and scan it with the model that is already trained. It does not retrain the model."
)


def _range_filter(column, label: str, series: pd.Series, key: str) -> tuple[int, int]:
    low, high = int(series.min()), int(series.max())
    if low >= high:  # a slider needs a real range
        column.caption(f"{label}: all values are {low:,}")
        return low, high
    # The key includes the range so a new dataset never inherits a stale, out-of-range slider value.
    return column.slider(label, low, high, (low, high), key=f"{key}_{low}_{high}")


# ---------------------------------------------------------------------------
# Explore Traffic
# ---------------------------------------------------------------------------


def _distribution_panel(ctx: Context) -> None:
    """Normal vs anomaly: from the label column if the file has one, else from the latest scan, else say why not."""
    labels = ctx.data.labels
    scan = get_scan(ctx)
    with panel("traffic_split"):
        if labels is not None and labels.notna().any():
            panel_title("Normal vs anomaly", "label column in the file")
            known = labels.dropna().astype(int)
            counts = {"Normal Traffic": int((known == 0).sum()), "Anomaly Detected": int((known == 1).sum())}
            source_note = f"{len(known):,} labelled rows. Labels are used only to evaluate the model."
        elif scan is not None:
            panel_title("Normal vs anomaly", "latest model scan")
            flagged = int(scan["is_anomaly"].sum())
            counts = {"Normal Traffic": len(scan) - flagged, "Anomaly Detected": flagged}
            source_note = "Model predictions, not ground truth."
        else:
            panel_title("Normal vs anomaly")
            render_html(ui.empty_state(
                "No labels and no scan",
                "This file has no label column and the dataset has not been scanned yet. Run a scan in Detection Center to see the model's split.",
                "radar",
            ))
            return
        frame = pd.DataFrame({"Class": list(counts), "Records": list(counts.values())})
        fig = px.pie(frame, names="Class", values="Records", hole=0.62, color="Class", color_discrete_map=PREDICTION_COLORS)
        fig.update_traces(sort=False, textinfo="percent", hovertemplate="%{label}: %{value:,} records (%{percent})<extra></extra>")
        show_chart(style_plotly(fig, 250), "traffic_split_chart")
        st.caption(source_note)


def _charts(filtered: pd.DataFrame) -> None:
    left, right = st.columns(2, gap="medium")
    with left, panel("traffic_ports"):
        panel_title("Top ports by connections")
        by_port = filtered.groupby("port", as_index=False)["connections"].sum()
        by_port["Port"] = by_port["port"].map(port_label)
        top = by_port.sort_values("connections", ascending=False).head(8)
        fig = px.bar(top, x="connections", y="Port", orientation="h", color_discrete_sequence=[CYAN], text="connections")
        fig.update_layout(yaxis=dict(autorange="reversed", type="category", dtick=1), xaxis_title="Connections", yaxis_title="")
        fig.update_traces(textposition="outside", cliponaxis=False, hovertemplate="%{y}: %{x:,} connections<extra></extra>")
        show_chart(style_plotly(fig, bar_height(len(top), 270)), "traffic_top_ports")
    with right, panel("traffic_scatter"):
        panel_title("Connections vs failed connections")
        sample = filtered.head(PLOT_LIMIT)
        fig = px.scatter(sample, x="connections", y="failed_connections", hover_data=["port", "bytes_sent", "bytes_received"],
                         color_discrete_sequence=[EMERALD])
        fig.update_layout(xaxis_title="Connections", yaxis_title="Failed connections")
        show_chart(style_plotly(fig, 270), "traffic_scatter_chart")
        if len(filtered) > PLOT_LIMIT:
            st.caption(f"Showing the first {PLOT_LIMIT:,} of {len(filtered):,} records.")

    with panel("traffic_hist"):
        panel_title("Distribution of one feature", "pick a feature to inspect its spread")
        h1, h2 = st.columns([2, 1], gap="medium")
        feature = h1.selectbox("Feature", list(NUMERIC_FEATURES), key="traffic_hist_feature")
        log_scale = h2.toggle("Log scale (counts)", value=False, key="traffic_hist_log")
        fig = px.histogram(filtered, x=feature, nbins=40, color_discrete_sequence=[VIOLET])
        fig.update_layout(xaxis_title=feature, yaxis_title="Records", bargap=0.05)
        if log_scale:
            fig.update_yaxes(type="log")
        show_chart(style_plotly(fig, 230), "traffic_hist_chart")


def _explore(ctx: Context) -> None:
    data = ctx.data.frame
    f1, f2, f3 = st.columns(3, gap="medium")
    ports = f1.multiselect("Port", sorted(int(p) for p in data["port"].unique()), format_func=port_label, key="traffic_ports")
    connections = _range_filter(f2, "Connections", data["connections"], "traffic_connections")
    failed = _range_filter(f3, "Failed connections", data["failed_connections"], "traffic_failed")
    filtered = filter_traffic(data, "", ports, connections, failed)

    render_html(ui.kpi_grid([
        ui.Kpi("Records", f"{len(filtered):,}", f"of {len(data):,} in the dataset", icon="database", accent="cyan"),
        ui.Kpi("Connections", f"{int(filtered['connections'].sum()):,}", "Sum over the shown records", icon="link", accent="emerald"),
        ui.Kpi("Failed connections", f"{int(filtered['failed_connections'].sum()):,}", "Sum over the shown records", icon="alert", accent="amber"),
        ui.Kpi("Traffic volume", format_bytes(filtered["bytes_sent"].sum() + filtered["bytes_received"].sum()), "Sent + received", icon="activity", accent="violet"),
    ]))

    if filtered.empty:
        callout("info", "No records match the current filters.")
        return
    split, stats = st.columns([1, 2], gap="medium")
    with split:
        _distribution_panel(ctx)
    with stats:
        with panel("traffic_summary"):
            panel_title("Dataset at a glance", "the filtered records")
            summary = filtered[list(NUMERIC_FEATURES)].agg(["min", "median", "mean", "max"]).T.reset_index(names="Feature")
            st.dataframe(summary.round(1), width="stretch", hide_index=True)
    _charts(filtered)

    with panel("traffic_table"):
        panel_title("Records", "search, sort and page through the filtered rows")
        table = filtered.assign(service=filtered["port"].map(KNOWN_PORTS).fillna(""))
        shown = explorer(
            table,
            "traffic_tbl",
            search_columns=["port", "service"],
            search_label="Search by port number or service name",
            search_hint="For example 443 or https",
            sort_columns=["port", "connections", "failed_connections", "bytes_sent", "bytes_received", "service"],
            default_sort="connections",
            empty_message="No rows match the search.",
        )
        st.download_button("Download filtered CSV", csv_bytes(shown), "filtered_traffic.csv", "text/csv", key="traffic_csv", width="stretch")


# ---------------------------------------------------------------------------
# Data & Model Information
# ---------------------------------------------------------------------------


def upload_controls() -> None:
    """The CSV uploader. The file is kept in the session so every page, and every rerun, uses it."""
    file_tab, web_tab = st.tabs(["Upload a file", "From a website"])
    with web_tab:
        web_import_controls()
    with file_tab:
        _file_upload()
    if stored_upload() is not None:
        st.button("Remove the loaded dataset and use the server dataset", key="upload_remove", on_click=remove_upload, width="stretch")


def _file_upload() -> None:
    nonce = st.session_state.get("upload_nonce", 0)
    uploaded = st.file_uploader(
        "Upload a CSV to explore and scan",
        type=["csv"],
        key=f"upload_csv_{nonce}",
        help="Required columns: " + ", ".join(FEATURE_COLUMNS) + ". Optional: label (0 = normal, 1 = anomaly). Maximum 25 MB.",
    )
    if uploaded is not None:
        content = uploaded.getvalue()
        current = st.session_state.get("upload")
        if current is None or current["name"] != uploaded.name or current["content"] != content:
            if len(content) > MAX_UPLOAD_BYTES:
                st.error("Upload rejected: the file is larger than 25 MB.")
                return
            store_upload(uploaded.name, content)
            log_event(f"CSV uploaded ({uploaded.name})", "Traffic Explorer", "Completed")
            st.rerun()


def _data_source_panel(ctx: Context) -> None:
    data = ctx.data
    path = ctx.settings.dataset_path
    with panel("info_data"):
        panel_title("Data source")
        if data.is_server_dataset:
            name, location = path.name, str(path.parent)
            size = format_bytes(path.stat().st_size) if path.is_file() else "N/A"
        else:
            upload = stored_upload()
            where = f"Downloaded from {upload.source}" if upload and upload.origin == "web" else "Uploaded in this session (kept in memory)"
            name, location = (upload.name if upload else data.label), where
            size = format_bytes(len(upload.getvalue())) if upload else "N/A"
        loaded = f"Loaded, {data.report.rows_valid:,} of {data.report.rows_in:,} rows valid"
        render_html(ui.status_rows([
            ("File name", name, "neutral"),
            ("Location", location, "neutral"),
            ("File size", size, "neutral"),
            ("Records (valid)", f"{data.report.rows_valid:,}", "good"),
            ("Features", ", ".join(FEATURE_COLUMNS), "neutral"),
            ("Label column", data.report.label_column or "None", "neutral"),
            ("Data loading", loaded, "good" if not data.report.rows_rejected else "warn"),
        ]))


def _model_panel(ctx: Context) -> None:
    info = ctx.model or {}
    evaluation = get_evaluation(ctx)
    with panel("info_model"):
        panel_title("Model")
        if not info.get("ready"):
            callout("warn", "The API reports no trained model. Start the backend with a valid dataset path, or retrain in Settings.")
            return
        preprocessing = str(info.get("preprocessing") or "none")
        render_html(ui.status_rows([
            ("Model type", "Isolation Forest, unsupervised", "neutral"),
            ("Trained at", format_utc(str(info["trained_at"])), "neutral"),
            ("Training rows", f"{info['training_rows']:,}", "neutral"),
            ("Contamination", str(info["contamination"]), "neutral"),
            ("Trees", str(info["n_estimators"]), "neutral"),
            ("Preprocessing", preprocessing, "neutral"),
            ("Evaluation", f"Run at {evaluation['evaluated_at']}" if evaluation else "Not run yet (see Detection Center)", "good" if evaluation else "warn"),
        ]))
        if evaluation:
            st.caption(evaluation["data"]["conclusion"])


def _information(ctx: Context) -> None:
    for level, message in ctx.notices:
        getattr(st, level)(message)
    callout("info", EXPLANATION)
    left, right = st.columns(2, gap="medium")
    with left:
        _data_source_panel(ctx)
    with right:
        _model_panel(ctx)
    with panel("info_upload"):
        panel_title("Use your own data", "optional")
        upload_controls()
    with st.expander("Dataset validation report"):
        render_validation_report(ctx.data.report)
    with st.expander("Allowed value ranges and preprocessing modes"):
        st.dataframe(
            pd.DataFrame({"Feature": list(FEATURE_LIMITS), "Minimum": [v[0] for v in FEATURE_LIMITS.values()], "Maximum": [v[1] for v in FEATURE_LIMITS.values()]}),
            width="stretch",
            hide_index=True,
        )
        st.caption("Preprocessing modes: " + ", ".join(PREPROCESSING_MODES) + ". none keeps raw values, log1p compresses large counts and bytes.")


def render_no_dataset(settings: Settings, notices: list[tuple[str, str]]) -> None:
    """Shown instead of any page when no usable dataset exists, so the user can still upload one."""
    page_header("Traffic Explorer", "A dataset is needed before anything else can be shown.")
    for level, message in notices:
        getattr(st, level)(message)
    st.error(
        "No usable dataset. Place a CSV with the columns " + ", ".join(FEATURE_COLUMNS) + f" at `{Path(settings.dataset_path)}`, or upload one below."
    )
    callout("info", EXPLANATION)
    with panel("info_upload"):
        panel_title("Upload a CSV")
        upload_controls()


def render(ctx: Context) -> None:
    page_header("Traffic Explorer", f"Dataset: {ctx.data.label}. These are records from a file, not live measurements.")
    explore_tab, info_tab = st.tabs(TABS)
    with explore_tab:
        _explore(ctx)
    with info_tab:
        _information(ctx)
