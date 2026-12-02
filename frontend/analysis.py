"""Pure helper functions for the dashboard (pandas only, no Streamlit).

Kept separate so they can be unit tested and so the page modules stay short.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

import pandas as pd

from backend.config import FEATURE_COLUMNS

NUMERIC_FEATURES: tuple[str, ...] = tuple(c for c in FEATURE_COLUMNS if c != "port")

KNOWN_PORTS = {
    20: "FTP-Data", 21: "FTP", 22: "SSH", 23: "Telnet", 25: "SMTP", 53: "DNS", 80: "HTTP",
    110: "POP3", 143: "IMAP", 443: "HTTPS", 3306: "MySQL", 3389: "RDP", 5432: "PostgreSQL",
    8080: "HTTP-Alt",
}
RARE_PORT_SHARE = 0.02  # a port seen in fewer than 2 % of records counts as rare


def format_bytes(value: float) -> str:
    amount = float(value)
    for unit in ("B", "KB", "MB", "GB"):
        if abs(amount) < 1024:
            return f"{amount:,.0f} B" if unit == "B" else f"{amount:,.1f} {unit}"
        amount /= 1024
    return f"{amount:,.1f} TB"


def port_label(port: int) -> str:
    port = int(port)
    name = KNOWN_PORTS.get(port)
    return f"{port} ({name})" if name else str(port)


def format_utc(iso_timestamp: str) -> str:
    """``2026-11-26T17:57:43+00:00`` -> ``2026-11-26 17:57:43 UTC`` (as stored by the model)."""
    parsed = datetime.fromisoformat(iso_timestamp.replace("Z", "+00:00"))
    return parsed.strftime("%Y-%m-%d %H:%M:%S") + " UTC"


def to_local(iso_timestamp: str) -> datetime:
    """Convert an ISO-8601 timestamp (usually UTC) to this computer's local time."""
    return datetime.fromisoformat(iso_timestamp.replace("Z", "+00:00")).astimezone()


# ---------------------------------------------------------------------------
# Where a record sits in the dataset, and why it might be unusual
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FeatureProfile:
    """Per-feature reference values taken from the dataset being analysed."""

    median: dict[str, float]
    p05: dict[str, float]
    p95: dict[str, float]
    port_share: dict[int, float]


def build_profile(data: pd.DataFrame) -> FeatureProfile:
    return FeatureProfile(
        median={c: float(data[c].median()) for c in NUMERIC_FEATURES},
        p05={c: float(data[c].quantile(0.05)) for c in NUMERIC_FEATURES},
        p95={c: float(data[c].quantile(0.95)) for c in NUMERIC_FEATURES},
        port_share={int(p): float(s) for p, s in data["port"].value_counts(normalize=True).items()},
    )


def percentile_rank(series: pd.Series, value: float) -> float:
    """Share of the series at or below ``value``, in percent."""
    return float((series <= value).mean() * 100) if len(series) else float("nan")


def position_label(percentile: float) -> str:
    if math.isnan(percentile):
        return "n/a"
    if percentile >= 95:
        return "Very high"
    if percentile >= 75:
        return "High"
    if percentile <= 5:
        return "Very low"
    if percentile <= 25:
        return "Low"
    return "Typical"


def explain_record(record: Mapping[str, int], profile: FeatureProfile, max_reasons: int = 3) -> list[str]:
    """Plain-language reasons a record stands out, strongest first.

    These describe how the record differs from the rest of the dataset. They are not the
    model's internal reasoning: an Isolation Forest flags unusual *combinations*, so the
    last fallback reason says so when no single value is extreme.
    """
    scored: list[tuple[float, str]] = []
    for name in NUMERIC_FEATURES:
        value, median = float(record[name]), profile.median[name]
        distance = abs(math.log1p(value) - math.log1p(median))
        if value > profile.p95[name] and value > median:
            ratio = f"{value / median:.0f}x the median" if median > 0 else "the median is 0"
            scored.append((distance, f"{name} = {value:,.0f} is above the dataset's 95th percentile ({ratio})."))
        elif value < profile.p05[name] and value < median:
            scored.append((distance, f"{name} = {value:,.0f} is below the dataset's 5th percentile (median {median:,.0f})."))
    port = int(record["port"])
    share = profile.port_share.get(port, 0.0)
    if share < RARE_PORT_SHARE:
        seen = "never seen" if share == 0 else f"seen in only {share:.1%} of records"
        scored.append((math.log1p(1 / max(share, 1e-3)) / 3, f"port {port} is {seen} in this dataset."))
    scored.sort(key=lambda item: item[0], reverse=True)
    reasons = [text for _, text in scored[:max_reasons]]
    return reasons or ["No single value is extreme; the combination of values is what the model finds unusual."]


def explain_frame(frame: pd.DataFrame, profile: FeatureProfile, max_reasons: int = 2) -> list[str]:
    """One joined reason string per row of ``frame`` (which must hold the five features)."""
    records = frame.loc[:, list(FEATURE_COLUMNS)].to_dict("records")
    return [" ".join(explain_record(r, profile, max_reasons)) for r in records]


def group_medians(scan: pd.DataFrame) -> pd.DataFrame:
    """Median of every numeric feature for flagged vs not flagged records, with the ratio."""
    medians = scan.groupby("is_anomaly")[list(NUMERIC_FEATURES)].median().T
    flagged = medians.get(True, pd.Series(0.0, index=medians.index))
    normal = medians.get(False, pd.Series(0.0, index=medians.index))
    out = pd.DataFrame({"Feature": list(NUMERIC_FEATURES), "Flagged (median)": flagged.to_numpy(), "Not flagged (median)": normal.to_numpy()})
    ratio = out["Flagged (median)"] / out["Not flagged (median)"].where(out["Not flagged (median)"] != 0)
    out["Ratio"] = ratio.round(2)
    return out


def filter_traffic(
    data: pd.DataFrame,
    query: str = "",
    ports: list[int] | None = None,
    connections: tuple[int, int] | None = None,
    failed: tuple[int, int] | None = None,
) -> pd.DataFrame:
    """Apply the Traffic Data filters. Every filter is optional; ranges are inclusive."""
    mask = pd.Series(True, index=data.index)
    text = query.strip().lower()
    if text:
        service = data["port"].map(KNOWN_PORTS).fillna("").str.lower()
        mask &= data["port"].astype(str).str.contains(text, regex=False) | service.str.contains(text, regex=False)
    if ports:
        mask &= data["port"].isin(ports)
    if connections is not None:
        mask &= data["connections"].between(connections[0], connections[1])
    if failed is not None:
        mask &= data["failed_connections"].between(failed[0], failed[1])
    return data[mask]


def scan_chunk_size(server_limit: int | None, preferred: int = 500) -> int:
    """Records per ``/predict/batch`` call: the preferred size, never above what the server accepts."""
    if server_limit is None or server_limit < 1:
        return preferred
    return max(1, min(preferred, int(server_limit)))


# ---------------------------------------------------------------------------
# Table helpers shared by every explorer (search, sort, pagination)
# ---------------------------------------------------------------------------

PAGE_SIZES = (10, 25, 50, 100)


def search_frame(frame: pd.DataFrame, query: str, columns: list[str] | None = None) -> pd.DataFrame:
    """Rows where any of ``columns`` (default: all) contains ``query``, ignoring case. Empty query keeps everything."""
    text = query.strip().lower()
    if not text or frame.empty:
        return frame
    names = [c for c in (columns or list(frame.columns)) if c in frame.columns]
    if not names:
        return frame
    mask = pd.Series(False, index=frame.index)
    for name in names:
        mask |= frame[name].astype(str).str.lower().str.contains(text, regex=False, na=False)
    return frame[mask]


def sort_frame(frame: pd.DataFrame, by: str | None, descending: bool = False) -> pd.DataFrame:
    """Stable sort by one column; ``None`` or an unknown column keeps the original order."""
    if by is None or by not in frame.columns or frame.empty:
        return frame
    return frame.sort_values(by, ascending=not descending, kind="stable")


def page_bounds(total: int, page_size: int, page: int) -> tuple[int, int, int, int]:
    """``(start, end, pages, page)`` for a 1-based ``page``, clamped into the valid range."""
    size = max(1, int(page_size))
    pages = max(1, math.ceil(max(0, total) / size))
    page = min(max(1, int(page)), pages)
    start = (page - 1) * size
    return start, min(start + size, max(0, total)), pages, page


def clock_format(prefs_24h: bool) -> str:
    """strftime pattern for a time of day, following the 12/24 hour display preference."""
    return "%H:%M:%S" if prefs_24h else "%I:%M:%S %p"


def severity_counts(scan: pd.DataFrame) -> dict[str, int]:
    """Rule-based severity counts for flagged records (High, Medium, Low), zero when absent."""
    flagged = scan[scan["is_anomaly"]] if "is_anomaly" in scan.columns else scan.iloc[0:0]
    counts = flagged["rule_severity"].value_counts() if "rule_severity" in flagged.columns else {}
    return {level: int(counts.get(level, 0)) for level in ("High", "Medium", "Low")}


# ---------------------------------------------------------------------------
# Live samples (real psutil readings, never simulated)
# ---------------------------------------------------------------------------


def interface_rates(previous: Mapping | None, current: Mapping) -> tuple[float | None, float | None, float | None]:
    """Bytes per second sent and received between two samples, plus the interval in seconds.

    Returns ``(None, None, None)`` when there is no earlier sample, when interface counters are missing,
    or when a counter went backwards (a reset), because a rate cannot be computed honestly then.
    """
    if not previous or not previous.get("interface_totals") or not current.get("interface_totals"):
        return None, None, None
    seconds = (to_local(current["collected_at"]) - to_local(previous["collected_at"])).total_seconds()
    sent = current["interface_totals"]["bytes_sent"] - previous["interface_totals"]["bytes_sent"]
    received = current["interface_totals"]["bytes_received"] - previous["interface_totals"]["bytes_received"]
    if seconds <= 0 or sent < 0 or received < 0:
        return None, None, None
    return sent / seconds, received / seconds, seconds


def history_entry(snapshot: Mapping, previous: Mapping | None) -> dict:
    """One row of the session history built from a real snapshot and the sample before it."""
    send_rate, recv_rate, seconds = interface_rates(previous, snapshot)
    totals = snapshot.get("interface_totals") or {}
    summary = snapshot["summary"]
    return {
        "Time": to_local(snapshot["collected_at"]).replace(tzinfo=None),
        "Active TCP": summary["active_tcp"],
        "Listening TCP": summary["listening_tcp"],
        "Other TCP": summary["transitional_tcp"],
        "UDP sockets": summary["udp_sockets"],
        "Total sockets": summary["total_sockets"],
        "Upload (KB/s)": None if send_rate is None else send_rate / 1024,
        "Download (KB/s)": None if recv_rate is None else recv_rate / 1024,
        "Interval (s)": seconds,
        "Bytes sent (since boot)": totals.get("bytes_sent"),
        "Bytes received (since boot)": totals.get("bytes_received"),
    }


def state_group(state: str) -> str:
    """Group a TCP state name the same way the backend does: Active, Listening or Transitional."""
    if state == "ESTABLISHED":
        return "Active"
    if state in ("LISTEN", "LISTENING"):
        return "Listening"
    return "Transitional"


def compare_with_dataset(record: Mapping[str, int], data: pd.DataFrame, profile: FeatureProfile) -> pd.DataFrame:
    """Each value of ``record`` next to the dataset median and its percentile, for the investigation tables."""
    rows = []
    port = int(record["port"])
    share = profile.port_share.get(port, 0.0)
    rows.append(
        {
            "Feature": "port",
            "Value": port_label(port),
            "Dataset median": "n/a",
            "Percentile in dataset": "n/a",
            "Position": "Seen in " + (f"{share:.1%} of records" if share else "no records"),
        }
    )
    for name in NUMERIC_FEATURES:
        pct_value = percentile_rank(data[name], record[name])
        rows.append(
            {
                "Feature": name,
                "Value": f"{int(record[name]):,}",
                "Dataset median": f"{profile.median[name]:,.0f}",
                "Percentile in dataset": f"{pct_value:.0f}",
                "Position": position_label(pct_value),
            }
        )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# The Overview greeting: plain-language status built only from real state
# ---------------------------------------------------------------------------


def greeting(now: datetime) -> str:
    """A time-of-day greeting for the Overview banner."""
    hour = now.hour
    if 5 <= hour < 12:
        return "Good morning"
    if 12 <= hour < 17:
        return "Good afternoon"
    if 17 <= hour < 22:
        return "Good evening"
    return "Working late"


@dataclass(frozen=True)
class Story:
    """One sentence about the state of the system, with a short tag and a tone (good, warn, bad, neutral)."""

    tag: str
    text: str
    tone: str


def _count(value: int, noun: str) -> str:
    return f"{value:,} {noun}" if value == 1 else f"{value:,} {noun}s"


def overview_story(
    *, online: bool, model_ready: bool, dataset_rows: int, scan_total: int | None = None, flagged: int = 0, high: int = 0
) -> Story:
    """Describe where things stand, using only the backend state and the latest scan (no live counters).

    Flagged records are always called flagged or unusual, never attacks: the model cannot know that.
    """
    if not online:
        return Story("Backend offline", "The backend is not answering, so scans and live readings are paused. Start the API, then press Refresh.", "bad")
    if not model_ready:
        return Story("Model not ready", "The API is running but the model is not ready yet, so scans are paused. Live network readings still work.", "warn")
    if scan_total is None:
        return Story(
            "Ready to scan",
            f"Everything is running. The dataset holds {_count(dataset_rows, 'record')} that have not been scanned yet. "
            "Run a scan to see how they look to the model.",
            "neutral",
        )
    if scan_total == 0:
        return Story("Nothing to scan", "The latest scan had no records to score.", "warn")
    if flagged == 0:
        return Story("All clear", f"The latest scan looked at {_count(scan_total, 'record')} and found nothing unusual.", "good")
    share = flagged / scan_total
    base = f"The latest scan flagged {flagged:,} of {_count(scan_total, 'record')} ({share:.1%}) as unusual."
    if high:
        return Story(
            "Needs a look",
            f"{base} {high:,} of them also show many failed connections. Open Threat Analysis to investigate. Flags are leads, not confirmed attacks.",
            "warn",
        )
    return Story("Mostly calm", f"{base} None of them show a high number of failed connections.", "good")
