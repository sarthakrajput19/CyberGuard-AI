"""Live Network: real, read-only operating system data.

Three kinds of numbers are kept visibly apart:
1. sockets from the OS connection table,
2. system-wide interface byte counters (not per connection),
3. model predictions, which exist only for dataset records and never for live data.

No packets are captured, no per-connection bandwidth is shown, and nothing is simulated.
"""

from __future__ import annotations

from datetime import datetime

import pandas as pd
import plotly.express as px
import streamlit as st

from .. import ui
from ..analysis import format_bytes, port_label, state_group
from ..api_client import ApiClient, ApiRequestError, ApiUnavailable
from ..common import (
    HISTORY_LIMIT,
    Context,
    callout,
    csv_bytes,
    interval_selector,
    log_event,
    monitor_interval,
    page_header,
    panel,
    panel_title,
    record_sample,
    render_html,
    resolve_names,
    set_pref,
    show_chart,
    stamp_text,
)
from ..explorer import explorer
from ..palette import CYAN, EMERALD, PROTOCOL_COLORS, STATE_GROUP_COLORS, VIOLET
from ..theme import bar_height, style_plotly

SNAPSHOT_LIMIT = 5_000
UNAVAILABLE = "Process info unavailable"

SOURCES = (
    ("1", "Operating system sockets", "The connection table Windows keeps (the source netstat reads). Real and read-only."),
    ("2", "Interface counters", "System-wide bytes since boot, summed over all adapters. Not per connection or per process."),
    ("3", "Model predictions", "Only for dataset records (Detection Center). Live sockets are never scored."),
)

__all__ = ["HISTORY_LIMIT", "connection_view", "fetch_snapshot", "render"]


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------


def fetch_snapshot(client: ApiClient, resolve: bool) -> str | None:
    """Fetch a snapshot into session state. Returns an error message, or None on success."""
    try:
        with st.spinner("Reading local network state..."):
            result = client.snapshot(limit=SNAPSHOT_LIMIT, resolve_processes=resolve)
    except (ApiUnavailable, ApiRequestError) as exc:
        return str(exc)
    snap = dict(result.data)
    snap["_resolve_requested"] = resolve
    snap["_fetched_at"] = datetime.now()
    st.session_state["previous_snapshot"] = st.session_state.get("snapshot")
    st.session_state["snapshot"] = snap
    record_sample(snap)
    log_event("Network snapshot", "Live Network", "Collected")
    return None


def _endpoint(addresses: pd.Series) -> list[str]:
    return [a if isinstance(a, str) and a else "-" for a in addresses]


def _process_text(frame: pd.DataFrame, requested: bool) -> pd.Series:
    """Process name, or an explicit reason why there is none (never a blank that looks like data)."""
    if not requested:
        return pd.Series(["Not requested"] * len(frame), index=frame.index)
    return frame["process"].where(frame["process"].notna(), UNAVAILABLE)


def connection_view(frame: pd.DataFrame, requested: bool = True) -> pd.DataFrame:
    """The connection explorer's table: the six socket columns plus the owning process."""
    return pd.DataFrame(
        {
            "Protocol": frame["protocol"],
            "Local address": _endpoint(frame["local_address"]),
            "Local port": pd.to_numeric(frame["local_port"]).astype("Int64"),
            "Remote address": _endpoint(frame["remote_address"]),
            "Remote port": pd.to_numeric(frame["remote_port"]).astype("Int64"),
            "Status": frame["state"],
            "Process": _process_text(frame, requested),
            "PID": pd.to_numeric(frame["pid"]).astype("Int64"),
        }
    )


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


def _process_note(frame: pd.DataFrame, requested: bool) -> None:
    if frame.empty:
        return
    if not requested:
        callout("info", "Process lookup is switched off, so the Process column is not filled in.")
        return
    missing = int(frame["process"].isna().sum())
    if missing:
        callout(
            "warn",
            f"Process information is unavailable for {missing:,} of {len(frame):,} sockets. Windows denied access "
            "to the owning process, or the process ended. Start the backend from an Administrator terminal to read more of them.",
        )


def _latest_rates() -> tuple[float | None, float | None]:
    history = st.session_state.get("live_history", [])
    latest = history[-1] if history else {}
    return latest.get("Upload (KB/s)"), latest.get("Download (KB/s)")


def _kpis(snap: dict) -> None:
    s = snap["summary"]
    totals = snap.get("interface_totals")
    up, down = _latest_rates()
    sent = format_bytes(totals["bytes_sent"]) if totals else "N/A"
    received = format_bytes(totals["bytes_received"]) if totals else "N/A"
    sent_note = f"Since boot. Now {format_bytes(up * 1024)}/s" if totals and up is not None else "Since boot, all adapters"
    recv_note = f"Since boot. Now {format_bytes(down * 1024)}/s" if totals and down is not None else "Since boot, all adapters"
    render_html(
        ui.kpi_grid(
            [
                ui.Kpi("Established TCP", f"{s['active_tcp']:,}", "State ESTABLISHED", icon="link", accent="emerald"),
                ui.Kpi("Listening TCP", f"{s['listening_tcp']:,}", "Waiting for clients", icon="listen", accent="cyan"),
                ui.Kpi("UDP sockets", f"{s['udp_sockets']:,}", "No connection state", icon="zap", accent="violet"),
                ui.Kpi("Total sockets", f"{s['total_sockets']:,}", "TCP + UDP, IPv4 + IPv6", icon="network", accent="blue"),
                ui.Kpi("Bytes sent", sent, sent_note, icon="upload", accent="teal"),
                ui.Kpi("Bytes received", received, recv_note, icon="download", accent="green"),
            ]
        )
    )


def _protocol_chart(snap: dict) -> None:
    s = snap["summary"]
    tcp = s["active_tcp"] + s["listening_tcp"] + s["transitional_tcp"]
    frame = pd.DataFrame({"Protocol": ["TCP", "UDP"], "Sockets": [tcp, s["udp_sockets"]]})
    frame = frame[frame["Sockets"] > 0]
    fig = px.pie(frame, names="Protocol", values="Sockets", hole=0.62, color="Protocol", color_discrete_map=PROTOCOL_COLORS)
    fig.update_traces(sort=False, textinfo="percent", hovertemplate="%{label}: %{value:,} sockets (%{percent})<extra></extra>")
    fig.add_annotation(text=f"<b>{s['total_sockets']:,}</b><br>sockets", showarrow=False, font=dict(size=14))
    show_chart(style_plotly(fig, 250), "live_protocol")


def _state_chart(snap: dict) -> None:
    counts = dict(snap.get("tcp_state_counts") or {})
    rows = [{"State": state, "Sockets": count, "Group": state_group(state)} for state, count in counts.items()]
    if snap["summary"]["udp_sockets"]:
        rows.append({"State": "UDP (no state)", "Sockets": snap["summary"]["udp_sockets"], "Group": "UDP"})
    if not rows:
        render_html(ui.empty_state("No sockets", "The operating system returned no sockets.", "network"))
        return
    frame = pd.DataFrame(rows).sort_values("Sockets", ascending=False)
    fig = px.bar(frame, x="Sockets", y="State", orientation="h", color="Group", color_discrete_map=STATE_GROUP_COLORS, text="Sockets")
    fig.update_layout(yaxis=dict(autorange="reversed", type="category", dtick=1), yaxis_title="", xaxis_title="Sockets")
    fig.update_traces(textposition="outside", cliponaxis=False, hovertemplate="%{y}: %{x:,} sockets<extra></extra>")
    show_chart(style_plotly(fig, bar_height(len(frame), 250, 28)), "live_states")


def _rate_chart() -> None:
    history = pd.DataFrame(st.session_state.get("live_history", []))
    mode = st.radio("Show", ("Rate (KB/s)", "Total since boot (MB)"), horizontal=True, key="live_rate_mode", label_visibility="collapsed")
    if mode == "Rate (KB/s)":
        data = history.dropna(subset=["Upload (KB/s)", "Download (KB/s)"]) if len(history) else history
        if len(data) >= 2:
            fig = px.line(data, x="Time", y=["Upload (KB/s)", "Download (KB/s)"], markers=True,
                          color_discrete_sequence=[EMERALD, CYAN], labels={"value": "KB/s", "variable": ""})
            show_chart(style_plotly(fig, 215), "live_rates_chart")
            return
        text = "A rate needs two readings a few seconds apart. Start monitoring or press Refresh now again."
    else:
        data = history.dropna(subset=["Bytes sent (since boot)", "Bytes received (since boot)"]) if len(history) else history
        if len(data) >= 2:
            data = data.assign(**{"Sent (MB)": data["Bytes sent (since boot)"] / 1024**2, "Received (MB)": data["Bytes received (since boot)"] / 1024**2})
            fig = px.line(data, x="Time", y=["Sent (MB)", "Received (MB)"], markers=True,
                          color_discrete_sequence=[EMERALD, CYAN], labels={"value": "MB since boot", "variable": ""})
            show_chart(style_plotly(fig, 215), "live_totals_chart")
            return
        text = "A trend needs at least two readings."
    render_html(ui.empty_state("Not enough readings yet", text, "activity"))


def _remote_port_chart(snap: dict, frame: pd.DataFrame) -> None:
    active = frame[frame["category"] == "active"]
    if active.empty or not active["remote_port"].notna().any():
        render_html(ui.empty_state("No established connections", "There are no established TCP connections with a remote port right now.", "link"))
        return
    per_port = active.groupby("remote_port").size().reset_index(name="Connections")
    per_port["Remote port"] = per_port["remote_port"].astype(int).map(port_label)
    per_port = per_port.sort_values("Connections", ascending=False).head(10)
    fig = px.bar(per_port, x="Connections", y="Remote port", orientation="h", color_discrete_sequence=[VIOLET], text="Connections")
    fig.update_layout(yaxis=dict(autorange="reversed", type="category", dtick=1), yaxis_title="", xaxis_title="Established connections")
    fig.update_traces(textposition="outside", cliponaxis=False, hovertemplate="%{y}: %{x:,} connections<extra></extra>")
    show_chart(style_plotly(fig, bar_height(len(per_port), 250)), "live_remote_ports")


def _charts(snap: dict, frame: pd.DataFrame) -> None:
    a, b = st.columns(2, gap="medium")
    with a, panel("live_protocol_panel"):
        panel_title("TCP vs UDP", "share of open sockets")
        _protocol_chart(snap)
    with b, panel("live_states_panel"):
        panel_title("Connection states", "TCP states and UDP sockets")
        _state_chart(snap)
    c, d = st.columns(2, gap="medium")
    with c, panel("live_rates_panel"):
        panel_title("Sent and received", "system-wide, from real readings")
        _rate_chart()
    with d, panel("live_summary_panel"):
        panel_title("Connection activity summary", "top remote ports, established TCP")
        _remote_port_chart(snap, frame)


def _interface_panel(snap: dict) -> None:
    with st.expander("Per-interface counters (system-wide, not per connection)"):
        if not snap.get("interfaces"):
            st.info("Interface counters are not available on this system.")
            return
        st.dataframe(pd.DataFrame(snap["interfaces"]), width="stretch", hide_index=True)


def _explorer_panel(snap: dict, frame: pd.DataFrame) -> None:
    with panel("live_connections"):
        panel_title("Connection explorer", "individual sockets from the operating system")
        if frame.empty:
            st.info("No sockets were returned.")
            return
        requested = bool(snap.get("_resolve_requested", True))
        _process_note(frame, requested)
        view = connection_view(frame, requested)
        shown = explorer(
            view,
            "live_conn",
            search_columns=["Local address", "Remote address", "Status", "Process", "Protocol"],
            search_label="Search sockets",
            search_hint="Address, status, process or protocol",
            filters={"Protocol": "Protocol", "Status": "Status"},
            sort_columns=["Protocol", "Local address", "Local port", "Remote address", "Remote port", "Status", "Process"],
            default_sort="Status",
            default_descending=False,
            empty_message="No sockets match the search and filters.",
        )
        st.download_button("Download filtered sockets (CSV)", csv_bytes(shown), "network_sockets_filtered.csv", "text/csv",
                           key="live_csv", width="stretch", disabled=shown.empty)


def render_snapshot() -> None:
    snap = st.session_state.get("snapshot")
    if not snap:
        render_html(ui.empty_state("No snapshot yet", "Press Refresh now or Start monitoring to read this computer's sockets.", "network"))
        return
    if snap["truncated"]:
        callout(
            "warn",
            f"The table shows the first {len(snap['connections']):,} of {snap['summary']['total_sockets']:,} sockets. "
            "All counts cover every socket.",
        )
    for warning in snap["warnings"]:
        callout("warn", warning)
    frame = pd.DataFrame(snap["connections"])
    _kpis(snap)
    _charts(snap, frame)
    _interface_panel(snap)
    _explorer_panel(snap, frame)
    with st.expander("What this method can and cannot measure"):
        availability = pd.DataFrame(snap["metric_availability"])
        availability["available"] = availability["available"].map({True: "Yes", False: "No"})
        st.dataframe(
            availability.rename(columns={"metric": "Metric", "available": "Available", "source": "Source", "note": "Note"}),
            width="stretch",
            hide_index=True,
        )
        callout(
            "info",
            "Bytes per connection and failed connections are not collected, so a live snapshot is not sent to the model. "
            "Nothing is estimated or filled with zeros. No packets are captured.",
        )


def _monitor_bar(online: bool) -> str:
    monitoring = bool(st.session_state.get("monitoring", False))
    snap = st.session_state.get("snapshot")
    interval = monitor_interval()
    if not online:
        state, note = ("Backend offline", "bad"), "No new snapshot can be taken until the API is running."
    elif monitoring:
        state, note = ("Live monitoring", "good"), f"A new snapshot every {interval} s. It pauses while you are on another page."
    else:
        state, note = ("Monitoring stopped", "neutral"), "Press Start monitoring, or Refresh now for one snapshot."
    started = st.session_state.get("monitor_started")
    pills = [
        ("Started", stamp_text(started) if monitoring and started else "Not running", "good" if monitoring else "neutral"),
        ("Last updated", stamp_text(snap["_fetched_at"]) if snap and snap.get("_fetched_at") else "No snapshot yet", "neutral"),
        ("Auto refresh", f"Every {interval} s" if monitoring else "Off", "good" if monitoring else "neutral"),
    ]
    return ui.monitor_bar(state, note, pills)


def live_view(client: ApiClient, resolve: bool) -> None:
    """Body of the auto-refreshing fragment: fetch, then render."""
    error = fetch_snapshot(client, resolve)
    render_html(_monitor_bar(True))
    if error:
        st.error(error)
    render_snapshot()


def _start_monitoring() -> None:
    st.session_state["monitoring"] = True
    st.session_state["monitor_started"] = datetime.now()
    log_event("Monitoring started", "Live Network", "Running")


def _stop_monitoring() -> None:
    st.session_state["monitoring"] = False
    log_event("Monitoring stopped", "Live Network", "Stopped")


def render(ctx: Context) -> None:
    page_header("Live Network", "Real sockets and counters read from this computer. Nothing is simulated and no packets are captured.")
    render_html(ui.source_legend(SOURCES))

    monitoring = bool(st.session_state.get("monitoring", False))
    c1, c2, c3, c4 = st.columns([1.1, 1, 1.2, 1.3], gap="small")
    if monitoring:
        c1.button("Stop monitoring", key="live_stop", on_click=_stop_monitoring, width="stretch", disabled=not ctx.online)
    else:
        c1.button("Start monitoring", key="live_start", on_click=_start_monitoring, type="primary", width="stretch", disabled=not ctx.online)
    refresh = c2.button("Refresh now", key="live_refresh", icon=":material/refresh:", width="stretch", disabled=not ctx.online)
    with c3:
        interval = interval_selector("live_interval")
    names = c4.toggle("Resolve process names", value=resolve_names(), key="live_names")
    set_pref("resolve_names", names)

    if not ctx.online:
        render_html(_monitor_bar(False))
        st.error(f"The API is offline, so no snapshot can be taken. {ctx.health.get('error', '')}")
        if st.session_state.get("snapshot"):
            st.caption("Showing the last snapshot taken in this session.")
            render_snapshot()
        return

    if monitoring:
        st.fragment(live_view, run_every=interval)(ctx.client, names)
        return
    if refresh or "snapshot" not in st.session_state:
        error = fetch_snapshot(ctx.client, names)
        if error:
            st.error(error)
    render_html(_monitor_bar(True))
    render_snapshot()
