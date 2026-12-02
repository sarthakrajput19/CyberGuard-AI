"""Overview: system status, live KPIs, dataset KPIs, charts, clock and calendar, recent activity.

Every number is read from this computer (psutil through the API) or comes from a dataset scan the
user ran. Where a chart needs data that does not exist (the dataset has no timestamps, no scan was
run yet) the panel says so and explains how to get the data. Nothing is invented to fill a chart.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

from .. import ui
from ..analysis import clock_format, format_bytes, greeting, overview_story, severity_counts
from ..api_client import ApiRequestError, ApiUnavailable
from ..common import (
    Context,
    callout,
    clear_api_caches,
    fetch_live_summary,
    get_scan_record,
    go_to,
    hour12,
    log_event,
    monitor_interval,
    panel,
    panel_title,
    record_sample,
    render_html,
    run_scan,
    show_chart,
    stamp_text,
    theme_mode,
    week_start,
)
from ..explorer import explorer
from ..palette import CYAN, EMERALD, PREDICTION_COLORS, PROTOCOL_COLORS, SEVERITY_COLORS, active
from ..theme import style_plotly
from ..widgets import PANEL_HEIGHT, clock_calendar_html, embed_html, fallback_clock_markup

EVENT_LIMIT = 8
TRAFFIC_CHART_HEIGHT = 330  # makes the traffic panel about as tall as the clock panel beside it
GOOD_STATUSES = {"Completed", "Success", "Collected", "Connected", "Running"}


def _refresh() -> None:
    clear_api_caches()
    st.session_state["last_refresh"] = datetime.now()


# ---------------------------------------------------------------------------
# Status bar
# ---------------------------------------------------------------------------


def _status_bar(ctx: Context) -> str:
    if not ctx.online:
        system = ("Backend offline", "bad")
        api = ("Offline", "bad")
    elif not ctx.model_ready:
        system = ("Model not ready", "warn")
        api = (f"Online, {ctx.health.get('latency_ms', 0):.0f} ms", "good")
    else:
        system = ("All systems operational", "good")
        api = (f"Online, {ctx.health.get('latency_ms', 0):.0f} ms", "good")
    if ctx.model_ready:
        model = ("Ready", "good")
    elif ctx.online:
        model = ("Not ready", "warn")
    else:
        model = ("Unavailable", "bad")
    monitoring = bool(st.session_state.get("monitoring", False))
    pills = [
        ("API", *api),
        ("Model", *model),
        ("Dataset", f"{ctx.data.report.rows_valid:,} rows", "good"),
        ("Monitoring", "Running" if monitoring else "Stopped", "good" if monitoring else "neutral"),
    ]
    refreshed = st.session_state.setdefault("last_refresh", datetime.now())
    return ui.status_bar(system, pills, stamp_text(refreshed))


# ---------------------------------------------------------------------------
# KPI cards
# ---------------------------------------------------------------------------


def _live_kpis(live: dict) -> list[ui.Kpi]:
    if not live["ok"]:
        reason = "Backend unavailable"
        return [
            ui.Kpi("Network connections", "N/A", reason, icon="network", accent="cyan"),
            ui.Kpi("Established connections", "N/A", reason, icon="link", accent="emerald"),
            ui.Kpi("Traffic sent", "N/A", reason, icon="upload", accent="blue"),
            ui.Kpi("Traffic received", "N/A", reason, icon="download", accent="violet"),
        ]
    summary = live["summary"]
    totals = live.get("interface_totals")
    sent = format_bytes(totals["bytes_sent"]) if totals else "N/A"
    received = format_bytes(totals["bytes_received"]) if totals else "N/A"
    counter_note = "Since boot, all adapters" if totals else "Counters unavailable"
    return [
        ui.Kpi("Network connections", f"{summary['total_sockets']:,}", "Open TCP and UDP sockets now", icon="network", accent="cyan"),
        ui.Kpi("Established connections", f"{summary['active_tcp']:,}", "TCP sockets in state ESTABLISHED", icon="link", accent="emerald"),
        ui.Kpi("Traffic sent", sent, counter_note, icon="upload", accent="blue"),
        ui.Kpi("Traffic received", received, counter_note, icon="download", accent="violet"),
    ]


def _scan_kpis(scan: pd.DataFrame | None) -> list[ui.Kpi]:
    if scan is None:
        note = "Run a dataset scan"
        return [
            ui.Kpi("Records scanned", "N/A", note, icon="database", accent="slate"),
            ui.Kpi("Detected anomalies", "N/A", note, icon="search-alert", accent="amber"),
            ui.Kpi("High-severity alerts", "N/A", note, icon="alert", accent="red"),
            ui.Kpi("Anomaly rate", "N/A", note, icon="activity", accent="teal"),
        ]
    flagged = int(scan["is_anomaly"].sum())
    high = severity_counts(scan)["High"]
    return [
        ui.Kpi("Records scanned", f"{len(scan):,}", "Dataset records scored by the model", icon="database", accent="slate"),
        ui.Kpi("Detected anomalies", f"{flagged:,}", "Statistically unusual, not confirmed attacks", icon="search-alert", accent="amber"),
        ui.Kpi("High-severity alerts", f"{high:,}", "Rule-based: many failed connections", icon="alert", accent="red" if high else "green"),
        ui.Kpi("Anomaly rate", f"{flagged / len(scan):.1%}", "Share of scanned records flagged", icon="activity", accent="teal"),
    ]


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------


def _traffic_panel() -> None:
    history = pd.DataFrame(st.session_state.get("live_history", []))
    with panel("ov_traffic"):
        panel_title("Network traffic over time", "real readings from this computer")
        mode = st.radio("Show", ("Transfer rate", "Socket counts"), horizontal=True, key="ov_traffic_mode", label_visibility="collapsed")
        if mode == "Transfer rate":
            rates = history.dropna(subset=["Upload (KB/s)", "Download (KB/s)"]) if len(history) else history
            if len(rates) >= 2:
                fig = px.line(rates, x="Time", y=["Upload (KB/s)", "Download (KB/s)"], markers=True,
                              color_discrete_sequence=[EMERALD, CYAN], labels={"value": "KB/s", "variable": ""})
                fig.update_traces(hovertemplate="%{y:,.1f} KB/s<extra>%{fullData.name}</extra>")
                show_chart(style_plotly(fig, TRAFFIC_CHART_HEIGHT), "ov_traffic_rates")
                return
            reason = "A transfer rate needs two readings a few seconds apart."
        else:
            columns = ["Active TCP", "Listening TCP", "Other TCP", "UDP sockets"]
            if len(history) >= 2:
                fig = px.line(history, x="Time", y=columns, markers=True, labels={"value": "Sockets", "variable": ""})
                show_chart(style_plotly(fig, TRAFFIC_CHART_HEIGHT), "ov_traffic_sockets")
                return
            reason = "A trend needs at least two readings."
        render_html(ui.empty_state(
            "Not enough live samples yet",
            f"{reason} The dataset has no timestamps, so this chart uses real readings taken while the dashboard is open. "
            "Press Refresh, turn on Auto refresh, or start monitoring in Live Network.",
            "activity",
        ))
        if st.button("Open Live Network", key="ov_open_live", width="stretch"):
            go_to("Live Network")
            st.rerun()


def _donut(counts: dict[str, int], colors: dict[str, str], unit: str, key: str) -> None:
    frame = pd.DataFrame({"Label": list(counts), "Count": list(counts.values())})
    frame = frame[frame["Count"] > 0]
    fig = px.pie(frame, names="Label", values="Count", hole=0.64, color="Label", color_discrete_map=colors)
    fig.update_traces(sort=False, textinfo="percent", marker=dict(line=dict(width=2, color="rgba(0,0,0,0)")),
                      hovertemplate=f"%{{label}}: %{{value:,}} {unit} (%{{percent}})<extra></extra>")
    fig.add_annotation(text=f"<b>{int(frame['Count'].sum()):,}</b><br>{unit}", showarrow=False, font=dict(size=14, color=active().text))
    show_chart(style_plotly(fig, 235), key)


def _scan_missing(ctx: Context, key: str) -> None:
    render_html(ui.empty_state("No scan yet", "Scan the dataset to see the model's normal and anomalous split.", "radar"))
    if st.button("Scan dataset now", key=key, disabled=not ctx.model_ready, width="stretch"):
        _scan(ctx)


def _scan(ctx: Context) -> None:
    try:
        run_scan(ctx)
    except (ApiUnavailable, ApiRequestError) as exc:
        st.error(f"Scan failed: {exc}")
        log_event("Dataset scan", "Overview", "Failed")
    else:
        log_event(f"Dataset scan ({len(ctx.data.frame):,} records)", "Overview", "Completed")
        st.rerun()


def _split_panel(ctx: Context, scan: pd.DataFrame | None) -> None:
    with panel("ov_split"):
        panel_title("Normal vs anomalous", "dataset scan")
        if scan is None:
            _scan_missing(ctx, "ov_scan_a")
        else:
            flagged = int(scan["is_anomaly"].sum())
            _donut({"Normal Traffic": len(scan) - flagged, "Anomaly Detected": flagged}, PREDICTION_COLORS, "records", "ov_split_chart")


def _severity_panel(ctx: Context, scan: pd.DataFrame | None) -> None:
    with panel("ov_severity"):
        panel_title("Threat severity", "flagged records, rule-based")
        if scan is None:
            _scan_missing(ctx, "ov_scan_b")
        else:
            counts = severity_counts(scan)
            frame = pd.DataFrame({"Severity": list(counts), "Records": list(counts.values())})
            fig = px.bar(frame, x="Severity", y="Records", color="Severity", color_discrete_map=SEVERITY_COLORS, text="Records")
            fig.update_layout(showlegend=False, xaxis_title="", yaxis_title="Flagged records")
            fig.update_traces(textposition="outside", cliponaxis=False, hovertemplate="%{x}: %{y:,} flagged records<extra></extra>")
            show_chart(style_plotly(fig, 235), "ov_severity_chart")


def _clock_panel(scan_record: dict | None) -> None:
    document = clock_calendar_html(scan_record["scanned_at"] if scan_record else None, hour12=hour12(), week_start=week_start(), mode=theme_mode())
    if not embed_html(document, PANEL_HEIGHT):
        render_html(fallback_clock_markup(hour12=hour12()))


def _protocol_panel(live: dict) -> None:
    with panel("ov_protocol"):
        panel_title("Protocol distribution", "live sockets")
        if not live["ok"]:
            render_html(ui.empty_state("No live data", "Protocol counts come from the operating system's socket table, which needs the backend.", "network"))
            return
        s = live["summary"]
        tcp = s["active_tcp"] + s["listening_tcp"] + s["transitional_tcp"]
        _donut({"TCP": tcp, "UDP": s["udp_sockets"]}, PROTOCOL_COLORS, "sockets", "ov_protocol_chart")


def _events_panel() -> None:
    log = st.session_state.get("audit_log", [])[:EVENT_LIMIT]
    events = []
    for row in log:
        status = row["Status"]
        tone = "bad" if status == "Failed" else "warn" if status == "Unreachable" else "good" if status in GOOD_STATUSES else "neutral"
        events.append({"time": row["Timestamp"], "title": row["Event"], "detail": f"{row['Source']}, {status}", "tone": tone})
    with panel("ov_events"):
        panel_title("Security events", "this session")
        render_html(ui.event_list(events))


def _activity_panel() -> None:
    history = pd.DataFrame(st.session_state.get("live_history", []))
    with panel("ov_activity"):
        panel_title("Recent network activity", "one row per real reading")
        if history.empty:
            render_html(ui.empty_state("No readings yet", "Each refresh of this page adds one real reading of this computer's sockets and counters.", "table"))
            return
        view = history.iloc[::-1].reset_index(drop=True)
        view.insert(0, "Sample", range(len(history), 0, -1))
        view["Time"] = [moment.strftime(clock_format(not hour12())) for moment in view["Time"]]
        view = view[["Sample", "Time", "Total sockets", "Active TCP", "Listening TCP", "Other TCP", "UDP sockets", "Upload (KB/s)", "Download (KB/s)"]]
        view[["Upload (KB/s)", "Download (KB/s)"]] = view[["Upload (KB/s)", "Download (KB/s)"]].round(1)
        explorer(view, "ov_activity", search_columns=["Time"], search_label="Search by time", search_hint="For example 09:",
                 sort_columns=list(view.columns), default_sort="Sample", empty_message="No readings match the search.")


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------


def _body(ctx: Context, fresh: bool) -> None:
    live: dict[str, Any] = fetch_live_summary(ctx.settings.api_url, fresh=fresh) if ctx.online else {"ok": False, "error": "The backend is offline."}
    if live["ok"]:
        record_sample(live)
    scan_record = get_scan_record(ctx)
    scan = scan_record["frame"] if scan_record else None

    if not live["ok"]:
        callout("warn", f"Live network figures are unavailable: {live.get('error', 'unknown error')}. Dataset figures below still work.")
    elif live.get("warnings"):
        callout("info", " ".join(live["warnings"]))

    render_html(ui.section_label("This computer, live"))
    render_html(ui.kpi_grid(_live_kpis(live)))
    render_html(ui.section_label("Dataset analysis, from the ML scan"))
    render_html(ui.kpi_grid(_scan_kpis(scan)))

    main, side = st.columns([2.3, 1], gap="medium")
    with main:
        _traffic_panel()
    with side:
        _clock_panel(scan_record)

    split, severity, protocol = st.columns(3, gap="medium")
    with split:
        _split_panel(ctx, scan)
    with severity:
        _severity_panel(ctx, scan)
    with protocol:
        _protocol_panel(live)

    events, activity = st.columns([1, 2], gap="medium")
    with events:
        _events_panel()
    with activity:
        _activity_panel()


def _hero(ctx: Context) -> str:
    """The welcome banner. It uses only the backend state and the latest scan, so it stays true between auto refreshes."""
    record = get_scan_record(ctx)
    scan = record["frame"] if record else None
    story = overview_story(
        online=ctx.online,
        model_ready=ctx.model_ready,
        dataset_rows=ctx.data.report.rows_valid,
        scan_total=len(scan) if scan is not None else None,
        flagged=int(scan["is_anomaly"].sum()) if scan is not None else 0,
        high=severity_counts(scan)["High"] if scan is not None else 0,
    )
    return ui.hero("Overview", greeting(datetime.now()), story.text, story.tag, story.tone)


def render(ctx: Context) -> None:
    render_html(_hero(ctx))
    render_html(_status_bar(ctx))

    controls = st.columns([1, 1.6, 4], gap="small")
    controls[0].button("Refresh", key="ov_refresh", on_click=_refresh, icon=":material/refresh:", width="stretch")
    auto = controls[1].toggle("Auto refresh", key="ov_auto", help=f"Re-reads this page every {monitor_interval()} s while it is open.")
    controls[2].caption(
        f"Auto refresh uses the interval from Settings ({monitor_interval()} s)." if auto
        else "Refresh reads the computer again. Auto refresh keeps doing it."
    )

    if auto and ctx.online:
        st.fragment(_body, run_every=monitor_interval())(ctx, True)
    else:
        _body(ctx, False)
