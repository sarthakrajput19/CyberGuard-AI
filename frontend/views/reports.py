"""Reports: four focused reports (each with a readable summary and the data behind it) and the full summary.

The downloads keep the names and widget keys they had before the redesign: validated dataset CSV (rep_data),
scan report CSV (rep_scan), complete summary (rep_md) and live snapshot CSV (rep_live). Every file is built from real
session data only, and a report without data says so instead of inventing numbers.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from .. import ui
from ..analysis import to_local
from ..common import (
    Context,
    callout,
    csv_bytes,
    get_evaluation,
    get_scan_record,
    page_header,
    panel,
    render_html,
)
from ..reporting import (
    build_dataset_report,
    build_detection_report,
    build_network_report,
    build_summary_markdown,
    build_threat_report,
)

MARKDOWN = "text/markdown"


def _snapshot_time(snapshot: dict | None) -> str | None:
    return to_local(snapshot["collected_at"]).strftime("%Y-%m-%d %H:%M:%S") if snapshot else None


def build_report(ctx: Context) -> str:
    """The complete summary (all sections in one Markdown file)."""
    scan_record = get_scan_record(ctx)
    evaluation = get_evaluation(ctx)
    snapshot = st.session_state.get("snapshot")
    return build_summary_markdown(
        dataset_label=ctx.data.label,
        report=ctx.data.report,
        model=ctx.model,
        scan=scan_record["frame"] if scan_record else None,
        scanned_at=scan_record["scanned_at"] if scan_record else None,
        scan_label=scan_record["dataset_label"] if scan_record else None,
        evaluation=evaluation["data"] if evaluation else None,
        snapshot=snapshot,
        snapshot_time=_snapshot_time(snapshot),
    )


def _status(ready: bool, ready_text: str, missing_text: str) -> None:
    render_html(f"<div style='margin:4px 0 8px'>{ui.chip(ready_text if ready else missing_text, 'good' if ready else 'warn')}</div>")


def _download(label: str, data: bytes, file_name: str, mime: str, key: str, disabled: bool = False) -> None:
    st.download_button(label, data, file_name, mime, key=key, width="stretch", disabled=disabled)


def render(ctx: Context) -> None:
    page_header("Reports", "Download the data and results of this session. Every file is built from real data only.")
    scan_record = get_scan_record(ctx)
    scan = scan_record["frame"] if scan_record else None
    scanned_at = scan_record["scanned_at"] if scan_record else None
    evaluation = get_evaluation(ctx)
    snapshot = st.session_state.get("snapshot")
    history = st.session_state.get("live_history", [])
    data = ctx.data.frame
    flagged = scan[scan["is_anomaly"]] if scan is not None else None

    render_html(ui.kpi_grid([
        ui.Kpi("Dataset records", f"{len(data):,}", ctx.data.label, icon="database", accent="cyan"),
        ui.Kpi("Last scan", scanned_at or "None", f"{len(scan):,} records scored" if scan is not None else "Run one in Detection Center", icon="clock", accent="violet"),
        ui.Kpi("Flagged by model", f"{len(flagged):,}" if flagged is not None else "N/A", "Latest scan", icon="search-alert", accent="amber"),
        ui.Kpi("Live readings", f"{len(history):,}", "Collected in this session", icon="activity", accent="emerald"),
    ]))

    left, right = st.columns(2, gap="medium")
    with left, panel("report_dataset"):
        render_html(ui.report_card("Dataset summary", "Where the data came from, how clean it is, feature statistics and the busiest ports.", "database", "cyan"))
        _status(True, "Ready", "")
        dataset_md = build_dataset_report(dataset_label=ctx.data.label, report=ctx.data.report, data=data)
        _download("Download dataset summary (Markdown)", dataset_md.encode("utf-8"), "dataset_summary.md", MARKDOWN, "rep_dataset_md")
        _download("Download dataset CSV", csv_bytes(data), "network_traffic_validated.csv", "text/csv", "rep_data")
    with right, panel("report_detection"):
        render_html(ui.report_card("Anomaly detection", "The model, the latest scan, and the evaluation if you ran one. Includes every scanned record as CSV.", "shield", "emerald"))
        _status(scan is not None, "Scan available", "Run a scan to fill this report")
        detection_md = build_detection_report(
            dataset_label=ctx.data.label, model=ctx.model, scan=scan, scanned_at=scanned_at,
            scan_label=scan_record["dataset_label"] if scan_record else None, evaluation=evaluation["data"] if evaluation else None,
        )
        _download("Download detection report (Markdown)", detection_md.encode("utf-8"), "anomaly_detection_report.md", MARKDOWN, "rep_detect_md")
        if scan is not None:
            _download("Download scan report CSV", csv_bytes(scan), "scan_report.csv", "text/csv", "rep_scan")
        else:
            _download("Download scan report CSV", b"", "scan_report.csv", "text/csv", "rep_scan_off", disabled=True)

    left, right = st.columns(2, gap="medium")
    with left, panel("report_threat"):
        render_html(ui.report_card("Threat analysis", "Flagged records, their rule-based severity, the busiest ports and the ten most isolated records.", "alert", "amber"))
        _status(flagged is not None, "Scan available", "Run a scan to fill this report")
        threat_md = build_threat_report(dataset_label=ctx.data.label, scan=scan, scanned_at=scanned_at)
        _download("Download threat report (Markdown)", threat_md.encode("utf-8"), "threat_analysis_report.md", MARKDOWN, "rep_threat_md")
        if flagged is not None and not flagged.empty:
            _download("Download flagged records CSV", csv_bytes(flagged), "flagged_records.csv", "text/csv", "rep_threat_csv")
        else:
            _download("Download flagged records CSV", b"", "flagged_records.csv", "text/csv", "rep_threat_csv_off", disabled=True)
    with right, panel("report_network"):
        render_html(ui.report_card("Network monitoring", "Real sockets and interface counters read from this computer, with the readings collected in this session.", "network", "violet"))
        has_sockets = bool(snapshot and snapshot["connections"])
        _status(snapshot is not None, "Snapshot available", "Take a snapshot in Live Network")
        network_md = build_network_report(snapshot=snapshot, snapshot_time=_snapshot_time(snapshot), history=history)
        _download("Download monitoring report (Markdown)", network_md.encode("utf-8"), "network_monitoring_report.md", MARKDOWN, "rep_network_md")
        if has_sockets:
            _download("Download snapshot CSV", csv_bytes(pd.DataFrame(snapshot["connections"])), "network_snapshot.csv", "text/csv", "rep_live")
        else:
            _download("Download snapshot CSV", b"", "network_snapshot.csv", "text/csv", "rep_live_off", disabled=True)

    with panel("report_summary"):
        render_html(ui.report_card("Complete summary", "Everything in one file: dataset checks, model details, scan results, evaluation, live network and limitations.", "file", "teal"))
        full = build_report(ctx)
        _download("Download complete summary (Markdown)", full.encode("utf-8"), "cyberguard_summary.md", MARKDOWN, "rep_md")
        with st.expander("Preview the complete summary"):
            st.markdown(full)
    callout("info", "Each report states what was measured, when, and what the numbers do not mean.")
