"""Pure frontend logic: palette, HTML builders, analysis helpers and the Markdown report.

None of this needs Streamlit, so it always runs.
"""

from __future__ import annotations

import colorsys
import re
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from backend.config import FEATURE_COLUMNS
from backend.dataset import validate_labelled
from backend.model import AnomalyDetector
from backend.schemas import NetworkData
from backend.service import predict_batch, run_evaluation
from frontend import palette, ui
from frontend.analysis import (
    PAGE_SIZES,
    build_profile,
    clock_format,
    compare_with_dataset,
    explain_frame,
    explain_record,
    filter_traffic,
    format_bytes,
    format_utc,
    group_medians,
    history_entry,
    interface_rates,
    page_bounds,
    percentile_rank,
    port_label,
    position_label,
    scan_chunk_size,
    search_frame,
    severity_counts,
    sort_frame,
    state_group,
    to_local,
)
from frontend.reporting import (
    build_dataset_report,
    build_detection_report,
    build_network_report,
    build_summary_markdown,
    build_threat_report,
)

ROOT = Path(__file__).resolve().parents[1]


# --------------------------------------------------------------------- palette
@pytest.mark.parametrize("foreground,background", palette.TEXT_PAIRS + palette.LIGHT_TEXT_PAIRS)
def test_every_text_colour_is_readable_on_every_surface(foreground, background):
    assert palette.contrast_ratio(foreground, background) >= 4.5, (foreground, background)


def test_contrast_helper_known_values():
    assert palette.contrast_ratio("#000000", "#ffffff") == pytest.approx(21.0)
    assert palette.contrast_ratio("#777777", "#777777") == pytest.approx(1.0)


def test_red_is_used_only_for_the_anomaly_and_high_severity_meanings():
    red = palette.RED
    users = {name for name, value in vars(palette).items() if isinstance(value, dict) and red in value.values()}
    assert users == {"SEVERITY_COLORS", "PREDICTION_COLORS", "ACCENTS"}  # ACCENTS only names the colour for explicit red cards
    assert palette.SEVERITY_COLORS["High"] == red and palette.PREDICTION_COLORS["Anomaly Detected"] == red
    assert red not in palette.CHART_COLORS


def _hsv(color: str) -> tuple[float, float, float]:
    r, g, b = (int(color[i : i + 2], 16) / 255 for i in (1, 3, 5))
    return colorsys.rgb_to_hsv(r, g, b)


def test_palette_is_cool_graphite_with_emerald_and_cyan_accents():
    for name in ("BG", "SURFACE", "SURFACE_ALT", "BORDER", "SIDEBAR_BG", "DIVIDER"):
        value = getattr(palette, name)
        r, g, b = (int(value[i : i + 2], 16) for i in (1, 3, 5))
        limit = 0x50 if name == "BORDER" else 0x40  # a border is a little lighter than the surfaces it separates
        assert max(r, g, b) < limit and b >= r, f"{name} should be a dark graphite (cool or neutral) tone"
    assert sum(int(palette.SIDEBAR_BG[i : i + 2], 16) for i in (1, 3, 5)) < sum(int(palette.BG[i : i + 2], 16) for i in (1, 3, 5)), "sidebar is darker than the page"
    r, g, b = (int(palette.TEXT[i : i + 2], 16) for i in (1, 3, 5))
    assert min(r, g, b) > 0xC8  # soft white
    for accent, low, high in ((palette.EMERALD, 140, 175), (palette.CYAN, 175, 200)):  # hue ranges in degrees
        assert low <= _hsv(accent)[0] * 360 <= high, accent


def test_there_is_no_brown_anywhere_in_the_palette():
    for value in palette.all_colors():
        hue, saturation, brightness = _hsv(value)
        brownish = 15 <= hue * 360 <= 50 and 0.25 <= saturation <= 0.75 and brightness <= 0.65
        assert not brownish, f"{value} reads as brown"


def test_every_colour_in_the_stylesheet_the_clock_and_the_streamlit_theme_comes_from_the_palette():
    import tomllib

    from frontend.theme import build_css
    from frontend.widgets import clock_calendar_html

    allowed = palette.all_colors()
    for text in (build_css("dark"), build_css("light"), clock_calendar_html(None), clock_calendar_html(None, mode="light")):
        assert {c.lower() for c in re.findall(r"#[0-9a-fA-F]{6}\b", text)} <= allowed
    config = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    theme_colors = [v for table in (config["theme"], config["theme"]["sidebar"]) for v in table.values() if isinstance(v, str) and v.startswith("#")]
    assert theme_colors and {c.lower() for c in theme_colors} <= allowed


def test_the_stylesheet_is_complete_and_has_the_navigation_and_card_rules():
    from frontend.theme import build_css

    css = build_css()
    assert not re.search(r"__[A-Z_]+__", css), "an unreplaced template token"
    assert css.count("{") == css.count("}")
    assert "\n\n" not in css  # a blank line would end the Markdown HTML block
    for needle in ('st-key-navitem_', 'st-key-navactive_', "st-key-panel_", ".kpi-grid", ".statusbar", "transition"):
        assert needle in css, needle


# ------------------------------------------------------------------------ ui
def test_html_builders_escape_everything_they_are_given():
    hostile = '<img src=x onerror="alert(1)">&'
    outputs = [
        ui.kpi_grid([ui.Kpi(hostile, hostile, hostile, "bad")]),
        ui.page_header(hostile, hostile),
        ui.panel_title(hostile, hostile),
        ui.callout("warn", hostile),
        ui.status_rows([(hostile, hostile, "good")]),
        ui.chip(hostile, "good"),
        ui.section_label(hostile),
        ui.source_legend([(hostile, hostile, hostile)]),
        ui.pill(hostile, hostile, "good"),
        ui.status_bar((hostile, "good"), [(hostile, hostile, "good")], hostile),
        ui.monitor_bar((hostile, "good"), hostile, [(hostile, hostile, "good")]),
        ui.event_list([{"time": hostile, "title": hostile, "detail": hostile, "tone": "good"}]),
        ui.empty_state(hostile, hostile),
        ui.report_card(hostile, hostile, "file", "cyan"),
        ui.hero(hostile, hostile, hostile, hostile, "good"),
    ]
    for markup in outputs:
        assert "<img" not in markup and "onerror=\"" not in markup
        assert "&lt;img" in markup


def test_html_builders_return_single_line_markup_without_blank_lines():
    markup = (
        ui.kpi_grid([ui.Kpi("A", "1", "note", icon="link", accent="emerald"), ui.Kpi("B", "2")])
        + ui.callout("info", "x")
        + ui.status_rows([("a", "b", "good")])
        + ui.status_bar(("Operational", "good"), [("API", "Online", "good")], "12:00:00 PM")
        + ui.monitor_bar(("Live", "good"), "note", [("Started", "now", "neutral")])
        + ui.event_list([])
        + ui.event_list([{"time": "t", "title": "x", "detail": "y", "tone": "bad"}])
        + ui.empty_state("a", "b")
        + ui.report_card("a", "b", "file", "cyan")
        + ui.hero("Overview", "Good morning", "All quiet.", "All clear", "good")
    )
    assert "\n" not in markup


def test_unknown_tones_fall_back_to_neutral():
    assert "acc-cyan" in ui.kpi_grid([ui.Kpi("A", "1", tone="neon")])  # an unknown tone gets the default accent
    assert "acc-red" in ui.kpi_grid([ui.Kpi("A", "1", tone="bad")]) and "acc-amber" in ui.kpi_grid([ui.Kpi("A", "1", tone="warn")])
    assert "acc-violet" in ui.kpi_grid([ui.Kpi("A", "1", accent="violet")])
    assert "callout-info" in ui.callout("shiny", "x")
    assert "chip-neutral" in ui.chip("x", "neon")


# ------------------------------------------------------------------- analysis
def test_format_bytes_and_port_label_and_time_helpers():
    assert format_bytes(0) == "0 B" and format_bytes(1023) == "1,023 B"
    assert format_bytes(1536) == "1.5 KB" and format_bytes(5 * 1024**3) == "5.0 GB"
    assert port_label(443) == "443 (HTTPS)" and port_label(4444) == "4444"
    assert format_utc("2026-11-26T17:57:43+00:00") == "2026-11-26 17:57:43 UTC"
    assert to_local("2026-11-26T17:57:43Z").utcoffset() is not None


def test_percentile_rank_and_position_labels():
    series = pd.Series(range(1, 101))
    assert percentile_rank(series, 50) == 50.0 and percentile_rank(series, 1000) == 100.0
    assert [position_label(p) for p in (100, 80, 50, 10, 1)] == ["Very high", "High", "Typical", "Low", "Very low"]
    assert position_label(float("nan")) == "n/a"
    assert percentile_rank(pd.Series([], dtype=float), 1) != percentile_rank(pd.Series([], dtype=float), 1)  # NaN


def test_explanations_name_the_real_reason_and_never_invent_one(training_frame, extreme_record, typical_record):
    profile = build_profile(training_frame)
    reasons = explain_record(extreme_record, profile)
    text = " ".join(reasons)
    assert "failed_connections = 900" in text and "95th percentile" in text
    assert len(reasons) <= 3  # only the strongest reasons are shown by default
    everything = " ".join(explain_record(extreme_record, profile, max_reasons=10))
    assert "port 4444 is never seen" in everything
    calm = explain_record(typical_record, profile)
    assert len(calm) == 1 and "combination" in calm[0]  # honest fallback, no made-up cause


def test_explain_frame_gives_one_reason_per_row(training_frame, extreme_record):
    profile = build_profile(training_frame)
    frame = pd.DataFrame([extreme_record, extreme_record])[list(FEATURE_COLUMNS)]
    assert len(explain_frame(frame, profile)) == 2


def test_group_medians_compares_flagged_with_not_flagged():
    scan = pd.DataFrame(
        {
            "is_anomaly": [True, True, False, False, False],
            "connections": [100, 300, 10, 20, 30],
            "bytes_sent": [1, 3, 10, 20, 30],
            "bytes_received": [2, 2, 2, 2, 2],
            "failed_connections": [0, 0, 0, 0, 0],
        }
    )
    table = group_medians(scan).set_index("Feature")
    assert table.loc["connections", "Flagged (median)"] == 200 and table.loc["connections", "Not flagged (median)"] == 20
    assert table.loc["connections", "Ratio"] == 10.0
    assert pd.isna(table.loc["failed_connections", "Ratio"])  # 0 / 0 is undefined, never a made-up number


def test_filter_traffic_combines_search_ports_and_ranges(training_frame):
    assert len(filter_traffic(training_frame)) == len(training_frame)
    only_443 = filter_traffic(training_frame, ports=[443])
    assert set(only_443["port"]) == {443}
    by_name = filter_traffic(training_frame, query="https")
    assert set(by_name["port"]) == {443}
    by_number = filter_traffic(training_frame, query="22")
    assert set(by_number["port"]) == {22}
    ranged = filter_traffic(training_frame, connections=(10, 20), failed=(0, 1))
    assert ranged["connections"].between(10, 20).all() and ranged["failed_connections"].between(0, 1).all()
    assert filter_traffic(training_frame, query="no-such-service").empty


# ---------------------------------------------------------------------- report
@pytest.fixture
def detector(settings):
    d = AnomalyDetector(settings)
    d.train_from_dataset()
    return d


def _scan_frame(detector, frame):
    batch = predict_batch(detector, [NetworkData(**r) for r in frame.to_dict("records")]).model_dump(mode="json")
    rows = []
    for item in batch["results"]:
        rows.append({**item["record"], "prediction": item["detection"]["prediction"], "is_anomaly": item["detection"]["is_anomaly"],
                     "anomaly_score": item["detection"]["anomaly_score"], "rule_severity": item["rule_based"]["level"],
                     "rule_reason": item["rule_based"]["reason"]})
    return pd.DataFrame(rows)


def test_report_without_labels_says_accuracy_cannot_be_established(detector, training_frame):
    frame, _, report = validate_labelled(training_frame)
    markdown = build_summary_markdown(
        dataset_label="sample.csv", report=report, model=detector.info(), scan=None,
        evaluation=run_evaluation(detector, None).model_dump(mode="json"), generated_at=datetime(2026, 11, 26, 10, 0, 0),
    )
    assert "Generated: 2026-11-26 10:00:00" in markdown
    assert "true accuracy cannot be established" in markdown.lower()
    assert "No scan has been run" in markdown and "No live snapshot" in markdown
    assert "Accuracy |" not in markdown and "Precision |" not in markdown
    assert "UTC" in markdown and "+00:00" not in markdown


def test_report_with_a_scan_and_labels_includes_real_metrics_only(detector, labelled_data):
    from backend.schemas import EvaluationRequest

    frame, labels = labelled_data
    request = EvaluationRequest(records=[NetworkData(**r) for r in frame.to_dict("records")], labels=[int(v) for v in labels])
    evaluation = run_evaluation(detector, request).model_dump(mode="json")
    _, _, report = validate_labelled(frame.assign(label=labels))
    scan = _scan_frame(detector, frame.head(60))
    markdown = build_summary_markdown(dataset_label="labelled.csv", report=report, model=detector.info(), scan=scan,
                                      scanned_at="2026-11-26 10:00:00", scan_label="labelled.csv", evaluation=evaluation)
    assert "Precision" in markdown and "Recall" in markdown and "Confusion matrix" in markdown
    assert "Records scanned" in markdown or "records" in markdown.lower()
    assert "confirmed" not in markdown.lower().replace("not confirmed", "")  # flags are never called confirmed attacks


def test_report_uses_the_documented_severity_thresholds(detector, training_frame):
    _, _, report = validate_labelled(training_frame)
    markdown = build_summary_markdown(dataset_label="x", report=report, model=None, scan=None)
    assert "10 or more is High" in markdown and "5 to 9 is Medium" in markdown


# ------------------------------------------------------- scan batching (the v3.0 failing test)
def test_scan_chunks_never_exceed_what_the_server_accepts():
    assert scan_chunk_size(5000, 500) == 500  # a generous server: keep the preferred size
    assert scan_chunk_size(50, 500) == 50  # the test settings: 120 rows become 3 requests
    assert scan_chunk_size(1, 500) == 1
    assert scan_chunk_size(None, 500) == 500 and scan_chunk_size(0, 500) == 500  # unknown limit: preferred size
    assert -(-120 // scan_chunk_size(50, 500)) == 3


# --------------------------------------------------------------- table helpers
def _table() -> pd.DataFrame:
    return pd.DataFrame({"port": [443, 80, 22, 8080], "status": ["ESTABLISHED", "LISTEN", "TIME_WAIT", "ESTABLISHED"], "n": [3, 1, 4, 2]})


def test_search_matches_any_column_ignores_case_and_is_not_a_regex():
    table = _table()
    assert search_frame(table, "") is table and search_frame(table, "   ") is table
    assert search_frame(table, "listen")["port"].tolist() == [80]
    assert search_frame(table, "80")["port"].tolist() == [80, 8080]
    assert search_frame(table, "established", ["status"])["port"].tolist() == [443, 8080]
    assert search_frame(table, "established", ["port"]).empty  # only the chosen columns are searched
    assert search_frame(table, ".*").empty  # characters are literal, not regex
    assert search_frame(table, "x", ["missing_column"]) is table  # nothing to search: keep everything


def test_sorting_is_stable_and_ignores_unknown_columns():
    table = _table()
    assert sort_frame(table, "n", True)["port"].tolist() == [22, 443, 8080, 80]
    assert sort_frame(table, "n", False)["port"].tolist() == [80, 8080, 443, 22]
    assert sort_frame(table, "status", False)["port"].tolist() == [443, 8080, 80, 22]  # ties keep the original order
    assert sort_frame(table, None) is table and sort_frame(table, "nope") is table


def test_page_bounds_clamp_into_the_valid_range():
    assert page_bounds(101, 25, 1) == (0, 25, 5, 1)
    assert page_bounds(101, 25, 5) == (100, 101, 5, 5)
    assert page_bounds(101, 25, 99) == (100, 101, 5, 5) and page_bounds(101, 25, 0) == (0, 25, 5, 1)
    assert page_bounds(0, 25, 3) == (0, 0, 1, 1)  # an empty table still has one (empty) page
    assert page_bounds(50, 25, 2) == (25, 50, 2, 2)
    assert set(PAGE_SIZES) == {10, 25, 50, 100}


def test_clock_format_follows_the_12_or_24_hour_preference():
    moment = datetime(2026, 11, 27, 21, 5, 3)
    assert moment.strftime(clock_format(prefs_24h=True)) == "21:05:03"
    assert moment.strftime(clock_format(prefs_24h=False)) == "09:05:03 PM"


def test_severity_counts_cover_only_flagged_records_and_every_level():
    scan = pd.DataFrame({"is_anomaly": [True, True, False, True], "rule_severity": ["High", "Low", "High", "High"]})
    assert severity_counts(scan) == {"High": 2, "Medium": 0, "Low": 1}
    assert severity_counts(scan.iloc[0:0]) == {"High": 0, "Medium": 0, "Low": 0}


def test_state_groups_match_the_backend_categories():
    assert [state_group(s) for s in ("ESTABLISHED", "LISTEN", "TIME_WAIT", "SYN_SENT", "CLOSE_WAIT")] == [
        "Active", "Listening", "Transitional", "Transitional", "Transitional"]


# ----------------------------------------------------------------- live samples
def _snapshot(at: str, sent: int, received: int) -> dict:
    return {
        "collected_at": at,
        "summary": {"active_tcp": 5, "listening_tcp": 3, "transitional_tcp": 2, "udp_sockets": 4, "total_sockets": 14},
        "interface_totals": {"bytes_sent": sent, "bytes_received": received},
    }


def test_interface_rates_come_from_two_real_readings_only():
    first, second = _snapshot("2026-11-26T10:00:00Z", 1000, 2000), _snapshot("2026-11-26T10:00:10Z", 11000, 4000)
    assert interface_rates(first, second) == (1000.0, 200.0, 10.0)
    assert interface_rates(None, second) == (None, None, None)  # one reading has no rate
    assert interface_rates(second, first) == (None, None, None)  # time going backwards
    assert interface_rates(first, _snapshot("2026-11-26T10:00:10Z", 500, 4000)) == (None, None, None)  # a counter reset
    assert interface_rates(first, {**second, "interface_totals": None}) == (None, None, None)


def test_history_entry_holds_counts_and_rates_in_the_units_the_charts_use():
    first, second = _snapshot("2026-11-26T10:00:00Z", 1000, 2000), _snapshot("2026-11-26T10:00:10Z", 11000, 4000)
    entry = history_entry(second, first)
    assert entry["Upload (KB/s)"] == pytest.approx(1000 / 1024) and entry["Download (KB/s)"] == pytest.approx(200 / 1024)
    assert entry["Total sockets"] == 14 and entry["Active TCP"] == 5 and entry["Bytes sent (since boot)"] == 11000
    assert history_entry(first, None)["Upload (KB/s)"] is None
    assert history_entry({**first, "interface_totals": None}, None)["Bytes sent (since boot)"] is None


def test_compare_with_dataset_lists_every_feature(detector, training_frame):
    frame, _, _ = validate_labelled(training_frame)
    profile = build_profile(frame)
    table = compare_with_dataset({"port": 443, "connections": 10, "bytes_sent": 5000, "bytes_received": 9000, "failed_connections": 2}, frame, profile)
    assert table["Feature"].tolist() == list(FEATURE_COLUMNS)
    assert set(table.columns) == {"Feature", "Value", "Dataset median", "Percentile in dataset", "Position"}
    assert table.iloc[0]["Value"] == "443 (HTTPS)"


# -------------------------------------------------------- the four focused reports
def _numbered(markdown: str) -> list[int]:
    return [int(n) for n in re.findall(r"^## (\d+)\. ", markdown, flags=re.M)]


def test_each_focused_report_numbers_its_sections_in_order(detector, training_frame):
    frame, _, report = validate_labelled(training_frame)
    scan = _scan_frame(detector, frame.head(80))
    history = [{"Time": datetime(2026, 11, 27, 9, 0, 0), "Upload (KB/s)": 1.5, "Download (KB/s)": 3.0},
               {"Time": datetime(2026, 11, 27, 9, 0, 5), "Upload (KB/s)": 2.5, "Download (KB/s)": 5.0}]
    snapshot = {**_snapshot("2026-11-27T09:00:05Z", 11000, 4000), "source": "psutil", "tcp_state_counts": {"ESTABLISHED": 5, "LISTEN": 3}}
    reports = [
        build_dataset_report(dataset_label="x.csv", report=report, data=frame),
        build_detection_report(dataset_label="x.csv", model=detector.info(), scan=scan, scanned_at="t", scan_label="x.csv", evaluation=None),
        build_threat_report(dataset_label="x.csv", scan=scan, scanned_at="t"),
        build_network_report(snapshot=snapshot, snapshot_time="2026-11-27 09:00:05", history=history),
    ]
    for markdown in reports:
        numbers = _numbered(markdown)
        assert numbers and numbers == list(range(1, len(numbers) + 1)), numbers
        assert markdown.startswith("# CyberGuard AI: ") and markdown.endswith("\n")
    assert "Feature statistics" in reports[0] and "Busiest ports" in reports[0]
    assert "Rule-based severity" in reports[2] and "not a confirmed attack" in reports[2]
    assert "TCP connection states" in reports[3] and "2.0 and 2.5" in reports[3] and "4.0 and 5.0" in reports[3]


def test_focused_reports_say_so_when_there_is_no_data(training_frame):
    _, _, report = validate_labelled(training_frame)
    assert "nothing to analyse" in build_threat_report(dataset_label="x", scan=None, scanned_at=None)
    assert "No scan has been run" in build_detection_report(dataset_label="x", model=None, scan=None, scanned_at=None, scan_label=None, evaluation=None)
    network = build_network_report(snapshot=None, snapshot_time=None, history=[])
    assert "No live snapshot" in network and "No readings were collected" in network
    assert "undefined" in build_network_report(snapshot=None, snapshot_time=None, history=[{"Time": datetime(2026, 11, 27), "Upload (KB/s)": None, "Download (KB/s)": None}])


# -------------------------------------------------------------------- hygiene
def test_no_em_or_en_dashes_anywhere_in_the_project():
    dashes = (chr(0x2014), chr(0x2013))  # built from code points so this file stays free of them
    suffixes = {".py", ".md", ".txt", ".toml", ".csv", ".js", ".bat", ".ini", ".html", ".svg"}
    offenders = []
    for path in ROOT.rglob("*"):
        if path.suffix not in suffixes or {"__pycache__", ".mypy_cache", ".pytest_cache", ".venv"} & set(path.parts):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if any(dash in text for dash in dashes):
            offenders.append(str(path.relative_to(ROOT)))
    assert not offenders, offenders


def test_the_seven_pages_are_exactly_the_requested_names():
    source = (ROOT / "frontend" / "dashboard.py").read_text(encoding="utf-8")
    block = source[source.index("PAGE_RENDERERS = {") : source.index("}", source.index("PAGE_RENDERERS = {"))]
    names = re.findall(r'"([^"]+)":', block)
    assert names == ["Overview", "Live Network", "Traffic Explorer", "Detection Center", "Threat Analysis", "Reports", "Settings"]
    icon_block = source[source.index("NAV_ICONS = {") : source.index("}", source.index("NAV_ICONS = {"))]
    assert re.findall(r'"([^"]+)":', icon_block) == names  # every page has an icon, in the same order


def test_every_icon_used_in_the_views_exists():
    used = set()
    for path in (ROOT / "frontend").rglob("*.py"):
        used |= set(re.findall(r'icon="([a-z-]+)"', path.read_text(encoding="utf-8")))
        used |= set(re.findall(r'"([a-z-]+)", "(?:cyan|emerald|amber|violet|teal|red|green|blue|slate)"\)', path.read_text(encoding="utf-8")))
    from frontend.icons import ICON_BODIES, svg

    assert used and used <= set(ICON_BODIES), used - set(ICON_BODIES)
    assert all(svg(name).startswith("<svg") and "\n" not in svg(name) for name in ICON_BODIES)


# ------------------------------------------------- v3.2: natural look, greeting and story
def test_rgba_builds_a_transparent_palette_colour():
    assert palette.rgba("#34d399", 0.25) == "rgba(52,211,153,0.25)"
    assert palette.rgba("#000000", 1) == "rgba(0,0,0,1)"
    assert palette.rgb("#22d3ee") == (34, 211, 238)
    for bad in (-0.1, 1.5):
        with pytest.raises(ValueError):
            palette.rgba("#34d399", bad)


def test_stylesheet_tints_come_from_the_palette_and_motion_can_be_switched_off():
    from frontend.theme import build_css

    css = build_css()
    assert not re.search(r"~[a-z_]+/\d+~", css), "an unreplaced tint token"
    emerald = palette.rgb(palette.EMERALD)
    assert f"rgba({emerald[0]},{emerald[1]},{emerald[2]}," in css
    assert "prefers-reduced-motion" in css, "animations must respect the operating system setting"
    assert ".hero" in css and "@keyframes rise" in css and "@keyframes pulse" in css
    assert "backdrop-filter" in css and "-webkit-backdrop-filter" in css


def test_metric_card_rows_pick_a_layout_from_their_card_count():
    from frontend.theme import build_css

    css = build_css()
    for count in (2, 3, 4, 6):
        markup = ui.kpi_grid([ui.Kpi(f"K{i}", str(i)) for i in range(count)])
        assert f"kpi-grid-n{count}" in markup and "kpi-grid" in markup
        assert f".kpi-grid-n{count}" in css
    assert "kpi-grid-n5" in ui.kpi_grid([ui.Kpi("A", "1")] * 5)  # other counts fall back to the auto-fit grid


@pytest.mark.parametrize(
    "hour,expected",
    [(0, "Working late"), (4, "Working late"), (5, "Good morning"), (11, "Good morning"), (12, "Good afternoon"),
     (16, "Good afternoon"), (17, "Good evening"), (21, "Good evening"), (22, "Working late"), (23, "Working late")],
)
def test_greeting_follows_the_hour(hour, expected):
    from frontend.analysis import greeting

    assert greeting(datetime(2026, 11, 27, hour, 30)) == expected


def test_overview_story_covers_every_state_and_never_claims_an_attack():
    from frontend.analysis import overview_story

    offline = overview_story(online=False, model_ready=False, dataset_rows=1000)
    assert (offline.tone, offline.tag) == ("bad", "Backend offline")
    not_ready = overview_story(online=True, model_ready=False, dataset_rows=1000)
    assert not_ready.tone == "warn" and "not ready" in not_ready.text
    waiting = overview_story(online=True, model_ready=True, dataset_rows=1000)
    assert waiting.tone == "neutral" and "1,000 records" in waiting.text and "not been scanned" in waiting.text
    assert "1 record " in overview_story(online=True, model_ready=True, dataset_rows=1).text
    nothing = overview_story(online=True, model_ready=True, dataset_rows=1000, scan_total=0)
    assert nothing.tone == "warn"
    clear = overview_story(online=True, model_ready=True, dataset_rows=1000, scan_total=500, flagged=0)
    assert (clear.tone, clear.tag) == ("good", "All clear") and "500 records" in clear.text
    calm = overview_story(online=True, model_ready=True, dataset_rows=1000, scan_total=1000, flagged=100, high=0)
    assert calm.tone == "good" and "100 of 1,000 records (10.0%)" in calm.text
    busy = overview_story(online=True, model_ready=True, dataset_rows=1000, scan_total=1000, flagged=100, high=12)
    assert busy.tone == "warn" and "12" in busy.text and "not confirmed attacks" in busy.text
    for story in (offline, not_ready, waiting, nothing, clear, calm, busy):
        assert "\n" not in story.text
        assert not re.search(r"attack (detected|found)|confirmed (attack|threat|breach)s? (found|detected)", story.text, re.I)


def test_hero_has_a_greeting_a_sentence_a_tag_and_a_tone():
    markup = ui.hero("Overview", "Good morning", "All quiet.", "All clear", "good")
    assert "hero-good" in markup and "Good morning" in markup and "All quiet." in markup and "All clear" in markup
    assert "hero-neutral" in ui.hero("a", "b", "c", "d", "neon")  # an unknown tone falls back
    assert "hero-tag" not in ui.hero("a", "b", "c")  # no tag, no badge


class _FakeTrace:
    def __init__(self, kind, mode=None, color=None) -> None:
        self.type, self.mode = kind, mode
        self.line = type("L", (), {"color": color})()
        self.updates: list[dict] = []

    def update(self, *args, **kwargs):
        self.updates.append(args[0] if args else kwargs)

    def to_plotly_json(self):
        return {"type": self.type}


class _FakeFigure:
    def __init__(self, traces, failing=()) -> None:
        self.data = traces
        self.calls: list[tuple] = []
        self.failing = set(failing)

    def _record(self, name, *args, **kwargs):
        if name in self.failing:
            raise ValueError(f"{name} is not supported by this Plotly")
        self.calls.append((name, args, kwargs))

    def update_layout(self, *args, **kwargs):
        self._record("update_layout", *args, **kwargs)

    def update_xaxes(self, *args, **kwargs):
        self._record("update_xaxes", *args, **kwargs)

    def update_yaxes(self, *args, **kwargs):
        self._record("update_yaxes", *args, **kwargs)

    def update_traces(self, *args, **kwargs):
        self._record("update_traces", *args, **kwargs)


def test_charts_get_smooth_lines_soft_fills_rounded_bars_and_separated_slices():
    from frontend.theme import style_plotly

    line = _FakeTrace("scatter", "lines+markers", palette.EMERALD)
    fig = style_plotly(_FakeFigure([line]), 250)
    assert line.updates[0]["line"]["shape"] == "spline"
    assert line.updates[1]["fill"] == "tozeroy" and line.updates[1]["fillcolor"] == palette.rgba(palette.EMERALD, 0.10)
    assert any(c[0] == "update_layout" and c[2].get("hovermode") == "x unified" for c in fig.calls)

    mixed = style_plotly(_FakeFigure([_FakeTrace("bar"), _FakeTrace("pie")]), 250)
    selectors = [c[2].get("selector") for c in mixed.calls if c[0] == "update_traces"]
    assert {"type": "bar"} in selectors and {"type": "pie"} in selectors
    assert not any(c[2].get("hovermode") for c in mixed.calls), "unified hover only suits line charts"


def test_a_plotly_without_a_cosmetic_option_never_breaks_the_chart():
    from frontend.theme import style_plotly

    fig = style_plotly(_FakeFigure([_FakeTrace("bar")], failing={"update_traces"}), 250)
    assert any(c[0] == "update_layout" for c in fig.calls), "the base look is still applied"


# ----------------------------------------------- v3.3: dark and light mode, glowing borders, colourful charts
def test_mode_helpers_accept_only_dark_and_light():
    assert palette.normalize_mode("light") == "light" and palette.normalize_mode("dark") == "dark"
    for junk in (None, "", "LIGHT", "blue", 3, ["light"]):
        assert palette.normalize_mode(junk) == "dark"
    try:
        assert palette.set_mode("light") == "light" and palette.active().name == "light"
        assert palette.set_mode("nonsense") == "dark" and palette.active().name == "dark"
    finally:
        palette.set_mode("dark")


def test_light_mode_is_light_and_dark_mode_is_dark():
    assert palette.relative_luminance(palette.LIGHT.bg) > 0.8 and palette.relative_luminance(palette.LIGHT.surface) > 0.9
    assert palette.relative_luminance(palette.DARK.bg) < 0.05
    assert palette.relative_luminance(palette.LIGHT.text) < 0.05 and palette.relative_luminance(palette.DARK.text) > 0.7
    assert palette.LIGHT.plotly_template == "plotly_white" and palette.DARK.plotly_template == "plotly_dark"


def test_chart_colours_become_deeper_in_light_mode_and_stay_put_in_dark_mode():
    assert palette.chart_color(palette.EMERALD, "dark") == palette.EMERALD
    deep = palette.chart_color(palette.EMERALD, "light")
    assert deep != palette.EMERALD and palette.contrast_ratio(deep, palette.LIGHT_SURFACE) >= 3.0, "graphics need 3:1 on white"
    for color in palette.CHART_COLORS:
        assert palette.contrast_ratio(palette.chart_color(color, "light"), palette.LIGHT_SURFACE) >= 3.0, color
        assert palette.contrast_ratio(color, palette.SURFACE) >= 3.0, color
    assert palette.chart_color("#123456", "light") == "#123456", "unknown colours are left alone"


def test_both_stylesheets_are_complete_and_only_light_mode_recolours_streamlit_widgets():
    from frontend.theme import build_css

    dark, light = build_css("dark"), build_css("light")
    for css in (dark, light):
        assert not re.search(r"__[A-Z0-9_]+__|~[a-z_]+/\d+~", css) and css.count("{") == css.count("}") and "\n\n" not in css
        for needle in ("st-key-themeactive_", "st-key-themebtn_", "@property --angle", "conic-gradient", "prefers-reduced-motion", ".crumb"):
            assert needle in css, needle
    assert palette.LIGHT.bg in light and palette.DARK.bg in dark and palette.DARK.bg not in light
    assert "stDataFrame\"] canvas" in light and "stFileUploaderDropzone" in light
    assert "stFileUploaderDropzone" not in dark, "dark mode is Streamlit's own base theme and needs no overrides"
    assert build_css("nonsense") == dark, "an unknown mode falls back to dark"


def test_cards_panels_and_the_status_bar_get_a_glowing_gradient_border():
    from frontend.theme import build_css

    css = build_css("dark")
    glow_rule = next(rule for rule in css.split("}") if ".statusbar" in rule and "border-box" in rule)
    for needle in ("1.5px solid transparent", "linear-gradient", "padding-box", "box-shadow"):
        assert needle in glow_rule
    assert "st-key-panel_" in glow_rule and "stExpander" in glow_rule
    assert ".kpi:hover" in css and "animation: orbit" in css, "a light circles the card on hover"


def test_every_chart_colour_is_distinct_and_there_are_many_of_them():
    assert len(set(palette.CHART_COLORS)) == len(palette.CHART_COLORS) >= 9
    assert palette.RED not in palette.CHART_COLORS


class _FakeBarTrace(_FakeTrace):
    def __init__(self, x, color=None):
        super().__init__("bar")
        self.x, self.y, self.marker = x, None, type("M", (), {"color": color})()

    def to_plotly_json(self):
        return {"type": "bar", "marker": {"color": self.marker.color}}


def test_a_single_series_of_bars_gets_one_colour_per_bar_but_meaningful_colours_are_kept():
    from frontend.theme import style_plotly

    plain = _FakeBarTrace(["a", "b", "c", "d"])
    style_plotly(_FakeFigure([plain]), 250)
    colours = plain.updates[0]["marker"]["color"]
    assert len(colours) == 4 and len(set(colours)) == 4

    mapped = [_FakeBarTrace(["High"], palette.RED), _FakeBarTrace(["Low"], palette.CYAN)]
    style_plotly(_FakeFigure(mapped), 250)
    assert all(not trace.updates for trace in mapped), "one trace per category keeps its meaning colour"

    solid = _FakeBarTrace(["a", "b"], palette.CYAN)
    style_plotly(_FakeFigure([solid]), 250)
    assert len(solid.updates[0]["marker"]["color"]) == 2


def test_light_mode_swaps_dark_chart_colours_for_deeper_ones():
    from frontend.theme import _recolor_for_light, style_plotly

    class Trace(_FakeBarTrace):
        def to_plotly_json(self):
            return {"type": "bar", "marker": {"color": [palette.EMERALD, palette.CYAN, "#123456"]}, "line": {"color": palette.RED}}

    trace = Trace(["a", "b", "c"], [palette.EMERALD, palette.CYAN, "#123456"])
    _recolor_for_light(_FakeFigure([trace]))
    changes = trace.updates[0]
    assert changes["marker"]["color"] == [palette.chart_color(palette.EMERALD, "light"), palette.chart_color(palette.CYAN, "light"), "#123456"]
    assert changes["line"]["color"] == palette.chart_color(palette.RED, "light")

    try:
        palette.set_mode("light")
        figure = style_plotly(_FakeFigure([_FakeTrace("pie")]), 250)
        layout = next(c[2] for c in figure.calls if c[0] == "update_layout" and "template" in c[2])
        assert layout["template"] == "plotly_white" and layout["font"]["color"] == palette.LIGHT.muted
    finally:
        palette.set_mode("dark")


def test_the_clock_follows_the_mode():
    from frontend.widgets import clock_calendar_html

    dark, light = clock_calendar_html(None, mode="dark"), clock_calendar_html(None, mode="light")
    assert palette.DARK.surface in dark and palette.LIGHT.surface in light and palette.LIGHT.surface not in dark
    assert clock_calendar_html(None, mode="nonsense") == dark
