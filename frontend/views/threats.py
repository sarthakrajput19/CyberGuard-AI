"""Threat Analysis: a SOC-style view of the records the model flagged.

A model flag means "statistically unusual". It is never presented as a confirmed attack, and the
rule-based severity is shown as its own column because it is a different signal. The dataset has no
timestamps, so no event time is shown: only the time the scan itself was run.
"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from backend.config import FEATURE_COLUMNS, SEVERITY_HIGH_FAILED, SEVERITY_MEDIUM_FAILED

from .. import ui
from ..analysis import (
    build_profile,
    compare_with_dataset,
    explain_frame,
    explain_record,
    format_bytes,
    group_medians,
    port_label,
    severity_counts,
)
from ..api_client import ApiRequestError, ApiUnavailable
from ..common import (
    PLOT_LIMIT,
    Context,
    callout,
    csv_bytes,
    get_scan_record,
    log_event,
    page_header,
    panel,
    panel_title,
    render_html,
    run_scan,
    show_chart,
)
from ..explorer import explorer
from ..palette import CYAN, PREDICTION_COLORS, SEVERITY_COLORS
from ..theme import bar_height, style_plotly

TABLE_LIMIT = 1_000  # most isolated flagged rows explained and shown at once
INVESTIGATE_LIMIT = 200
SEVERITY_TONE = {"High": "bad", "Medium": "warn", "Low": "good"}


def _ensure_scan(ctx: Context) -> dict | None:
    record = get_scan_record(ctx)
    if record is not None:
        return record
    render_html(ui.empty_state("No scan results for this dataset yet", "Run a dataset scan to see the records the model flags.", "radar"))
    if st.button("Run dataset scan now", key="threat_scan", type="primary", disabled=not ctx.model_ready):
        try:
            run_scan(ctx)
        except (ApiUnavailable, ApiRequestError) as exc:
            st.error(f"Scan failed: {exc}")
            log_event("Dataset scan", "Threat Analysis", "Failed")
        else:
            log_event(f"Dataset scan ({len(ctx.data.frame):,} records)", "Threat Analysis", "Completed")
            record = get_scan_record(ctx)
    return record


def _overview(scan: pd.DataFrame, flagged: pd.DataFrame) -> None:
    counts = severity_counts(scan)
    render_html(ui.kpi_grid([
        ui.Kpi("Flagged by model", f"{len(flagged):,}", f"{len(flagged) / len(scan):.1%} of {len(scan):,} scanned", "warn" if len(flagged) else "good", icon="search-alert"),
        ui.Kpi("Severity High", f"{counts['High']:,}", f"{SEVERITY_HIGH_FAILED} or more failed connections", icon="alert", accent="red" if counts["High"] else "slate"),
        ui.Kpi("Severity Medium", f"{counts['Medium']:,}", f"{SEVERITY_MEDIUM_FAILED} to {SEVERITY_HIGH_FAILED - 1} failed connections", icon="flag", accent="amber"),
        ui.Kpi("Severity Low", f"{counts['Low']:,}", "Flagged, but few failed connections", icon="check", accent="cyan"),
    ]))
    callout(
        "info",
        "Two separate signals. Model flag: the record is statistically unusual compared with the dataset. "
        f"Rule severity: a fixed threshold on failed connections ({SEVERITY_HIGH_FAILED} or more is High, "
        f"{SEVERITY_MEDIUM_FAILED} or more is Medium). They often disagree, and neither proves an attack.",
    )


def _charts(scan: pd.DataFrame, flagged: pd.DataFrame) -> None:
    left, right = st.columns(2, gap="medium")
    with left, panel("threat_severity"):
        panel_title("Severity distribution", "flagged records, rule-based")
        counts = severity_counts(scan)
        frame = pd.DataFrame({"Severity": list(counts), "Records": list(counts.values())})
        fig = px.bar(frame, x="Severity", y="Records", color="Severity", color_discrete_map=SEVERITY_COLORS, text="Records")
        fig.update_layout(showlegend=False, xaxis_title="", yaxis_title="Flagged records")
        fig.update_traces(textposition="outside", cliponaxis=False, hovertemplate="%{x}: %{y:,} flagged records<extra></extra>")
        show_chart(style_plotly(fig, 260), "threat_severity_chart")
    with right, panel("threat_ports"):
        panel_title("Ports with the most flagged records")
        by_port = flagged.groupby("port").size().reset_index(name="Flagged")
        by_port["Port"] = by_port["port"].map(port_label)
        top = by_port.sort_values("Flagged", ascending=False).head(8)
        fig = px.bar(top, x="Flagged", y="Port", orientation="h", color_discrete_sequence=[CYAN], text="Flagged")
        fig.update_layout(yaxis=dict(autorange="reversed", type="category", dtick=1), yaxis_title="", xaxis_title="Flagged records")
        fig.update_traces(textposition="outside", cliponaxis=False, hovertemplate="%{y}: %{x:,} flagged<extra></extra>")
        show_chart(style_plotly(fig, bar_height(len(top), 260)), "threat_ports_chart")
    with panel("threat_scatter"):
        panel_title("All scanned records", "connections vs failed connections, hover for details")
        fig = px.scatter(
            scan.head(PLOT_LIMIT), x="connections", y="failed_connections", color="prediction",
            hover_data=["port", "bytes_sent", "bytes_received", "anomaly_score"], color_discrete_map=PREDICTION_COLORS,
        )
        fig.update_layout(xaxis_title="Connections", yaxis_title="Failed connections")
        show_chart(style_plotly(fig, 280), "threat_scatter_chart")
        if len(scan) > PLOT_LIMIT:
            st.caption(f"Showing the first {PLOT_LIMIT:,} of {len(scan):,} scanned records.")


def _records_table(ctx: Context, flagged: pd.DataFrame) -> pd.DataFrame:
    """The flagged-records explorer. Returns the filtered raw rows (used for download and investigation)."""
    profile = build_profile(ctx.data.frame)
    base = flagged.head(TABLE_LIMIT).copy()
    base["reason"] = explain_frame(base, profile)
    display = pd.DataFrame(
        {
            "Rule severity": base["rule_severity"],
            "Port": base["port"].map(port_label),
            "Connections": base["connections"],
            "Failed": base["failed_connections"],
            "Bytes sent": base["bytes_sent"].map(format_bytes),
            "Bytes received": base["bytes_received"].map(format_bytes),
            "Anomaly score": base["anomaly_score"].round(4),
            "Why it stands out": base["reason"],
        },
        index=base.index,
    )
    with panel("threat_records"):
        panel_title("Anomaly records", "search, filter and sort the flagged rows")
        view = explorer(
            base,
            "threat_tbl",
            search_columns=["port", "rule_severity", "reason"],
            search_label="Search records",
            search_hint="Port, severity or a word from the reason",
            filters={"rule_severity": "Rule severity", "port": "Port"},
            sort_columns=["anomaly_score", "rule_severity", "port", "connections", "failed_connections", "bytes_sent", "bytes_received"],
            default_sort="anomaly_score",
            default_descending=False,
            display=display,
            empty_message="No flagged records match the search and filters.",
        )
        if len(flagged) > TABLE_LIMIT:
            st.caption(f"The table covers the {TABLE_LIMIT:,} most isolated of {len(flagged):,} flagged records. Download the scan CSV in Reports for all of them.")
        st.caption("Reasons compare each record with the dataset's median and 5th/95th percentiles. They describe the difference, they do not validate the flag.")
        st.download_button("Download flagged CSV", csv_bytes(view), "flagged_records.csv", "text/csv", key="threat_csv", width="stretch", disabled=view.empty)
    return view


def _investigation(ctx: Context, view: pd.DataFrame, scanned_at: str) -> None:
    with panel("threat_detail"):
        panel_title("Investigation", "pick one flagged record to see everything known about it")
        if view.empty:
            st.caption("No record to investigate with the current filters.")
            return
        options = list(view.index[:INVESTIGATE_LIMIT])

        def label(index: int) -> str:
            row = view.loc[index]
            return f"Record {index}: {port_label(int(row['port']))}, score {row['anomaly_score']:.3f}, {row['rule_severity']}"

        chosen = st.selectbox("Investigate a record", options, format_func=label, key="threat_pick")
        row = view.loc[chosen]
        payload = {name: int(row[name]) for name in FEATURE_COLUMNS}
        profile = build_profile(ctx.data.frame)

        left, right = st.columns(2, gap="medium")
        with left:
            render_html(ui.section_label("Record"))
            render_html(ui.status_rows([
                ("Destination port", port_label(payload["port"]), "neutral"),
                ("Connections", f"{payload['connections']:,}", "neutral"),
                ("Failed connections", f"{payload['failed_connections']:,}", "warn" if payload["failed_connections"] else "neutral"),
                ("Bytes sent", format_bytes(payload["bytes_sent"]), "neutral"),
                ("Bytes received", format_bytes(payload["bytes_received"]), "neutral"),
                ("Event time", "Not available in this dataset", "neutral"),
                ("Scan run at", scanned_at, "neutral"),
            ]))
        with right:
            render_html(ui.section_label("Signals"))
            render_html(ui.status_rows([
                ("Model (Isolation Forest)", "Anomaly", "bad"),
                ("Anomaly score", f"{row['anomaly_score']:.4f} (below 0 is flagged)", "neutral"),
                ("Rule-based severity", str(row["rule_severity"]), SEVERITY_TONE[str(row["rule_severity"])]),
            ]))
            st.caption(str(row["rule_reason"]))
            callout("warn", "A flag means unusual, not malicious. Check this record against other evidence before acting on it.")
        reasons = explain_record(payload, profile, max_reasons=5)
        callout("info", "Why it stands out: " + " ".join(reasons))
        with st.expander("Compare every value with the dataset"):
            st.dataframe(compare_with_dataset(payload, ctx.data.frame, profile), width="stretch", hide_index=True)


def render(ctx: Context) -> None:
    page_header("Threat Analysis", "Records the model flagged as unusual, with reasons. A flag is a lead to check, not a confirmed attack.")
    record = _ensure_scan(ctx)
    if record is None:
        return
    scan = record["frame"]
    flagged = scan[scan["is_anomaly"]].sort_values("anomaly_score")
    _overview(scan, flagged)
    if flagged.empty:
        callout("good", "The latest scan flagged no records.")
        return
    _charts(scan, flagged)
    view = _records_table(ctx, flagged)
    _investigation(ctx, view, record["scanned_at"])
    with st.expander("Feature differences between flagged and not flagged records"):
        st.dataframe(group_medians(scan), width="stretch", hide_index=True)
        st.caption("Median of each feature for flagged vs not flagged records. A ratio far from 1 shows what separates the two groups.")
