"""Clock and calendar panel: structure, safety, and behaviour (via Node when available)."""

from __future__ import annotations

import calendar
import json
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from frontend.widgets import PANEL_HEIGHT, clock_calendar_html, fallback_clock_markup

DRIVER = Path(__file__).with_name("clock_driver.js")
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


def run_driver(html: str, **request) -> dict:
    assert NODE is not None
    result = subprocess.run(
        [NODE, str(DRIVER), json.dumps(request)], input=html, capture_output=True, text=True, encoding="utf-8", timeout=60, check=False
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


# ------------------------------------------------------------------ structure
def test_document_is_self_contained_and_has_every_element():
    doc = clock_calendar_html(None)
    assert doc.lstrip().lower().startswith("<!doctype html>")
    assert doc.count("<script>") == 1 and doc.count("</script>") == 1
    for element_id in ("time", "ampm", "day", "date", "zone", "month", "grid", "prev", "next", "today", "picked", "scan"):
        assert f'id="{element_id}"' in doc
    assert "http://" not in doc and "https://" not in doc  # no external requests
    assert not re.search(r"__[A-Z_]+__", doc)


def test_the_page_contains_no_hardcoded_date_or_time():
    doc = clock_calendar_html(None)
    assert "LAST_SCAN = null" in doc
    # Only the 2024 weekday-name reference (a known Monday) may appear; it is never displayed.
    assert re.findall(r"\b(?:19|20)\d{2}\b", doc) == ["2024"]
    assert clock_calendar_html(None) == doc  # nothing time-dependent is baked in


def test_display_preferences_are_injected_as_literals_and_validated():
    assert "HOUR12 = true" in clock_calendar_html(None) and "HOUR12 = false" in clock_calendar_html(None, hour12=False)
    assert "WEEK_START = 1" in clock_calendar_html(None) and "WEEK_START = 0" in clock_calendar_html(None, week_start=0)
    with pytest.raises(ValueError):
        clock_calendar_html(None, week_start=3)


def test_last_scan_is_injected_as_a_literal_from_a_datetime_or_a_string():
    stamp = datetime(2026, 11, 26, 9, 5, 3)
    assert 'LAST_SCAN = "2026-11-26 09:05:03"' in clock_calendar_html(stamp)
    assert 'LAST_SCAN = "2026-11-26 09:05:03"' in clock_calendar_html("2026-11-26 09:05:03")


def test_a_hostile_scan_label_cannot_end_the_script_block():
    doc = clock_calendar_html('</script><script>alert("x")</script>')
    assert doc.count("</script>") == 1
    assert "\\u003c/script" in doc


def test_fallback_markup_is_escaped_html():
    markup = fallback_clock_markup(datetime(2026, 11, 26, 9, 5, 3))
    assert "09:05:03 AM" in markup and "Thursday" in markup and "26 November 2026" in markup
    assert "\n" not in markup
    assert "21:05:03" in fallback_clock_markup(datetime(2026, 11, 26, 21, 5, 3), hour12=False)


def test_panel_height_is_an_int_for_st_iframe():
    assert isinstance(PANEL_HEIGHT, int) and not isinstance(PANEL_HEIGHT, bool)


# ------------------------------------------------------------------ behaviour
@needs_node
def test_calendar_matrix_matches_pythons_calendar_for_six_years():
    months = [(y, m, ws) for y in range(2023, 2029) for m in range(12) for ws in (0, 1)]
    weeks = run_driver(clock_calendar_html(None), matrix=months)["matrix"]
    for (year, month, week_start), got in zip(months, weeks):
        first_weekday = 6 if week_start == 0 else 0  # Python: Monday = 0, Sunday = 6
        expected = [[d or None for d in week] for week in calendar.Calendar(first_weekday).monthdayscalendar(year, month + 1)]
        assert got == expected, (year, month + 1, week_start)


@needs_node
def test_clock_shows_the_system_time_day_and_date():
    out = run_driver(clock_calendar_html(None))
    assert re.fullmatch(r"\d{2}:\d{2}:\d{2}", out["time"]) and out["ampm"] in ("AM", "PM")
    assert out["day"] == out["expectedDay"]
    assert str(datetime.now().year) in out["date"]
    assert out["scanText"] == "No scan in this session"
    assert 0 < out["nextScheduledMs"] <= 1005  # the next tick is aligned to the next second


@needs_node
def test_exactly_today_is_highlighted_and_navigation_works():
    out = run_driver(clock_calendar_html(None))
    assert out["todayCells"] == [out["expectedToday"]]
    assert len(out["headerCells"]) == 7
    assert out["monthAfterNext"] != out["month"]
    assert out["todayAfterNext"] == []  # next month has no "today"
    assert out["monthAfterPrev"] not in (out["month"], out["monthAfterNext"])
    assert out["monthAfterToday"] == out["month"]
    assert out["todayAfterToday"] == [out["expectedToday"]]


@needs_node
def test_the_page_updates_by_itself_after_midnight():
    out = run_driver(clock_calendar_html(None))
    assert out["todayLater"] == [out["expectedLater"]]
    assert out["dateLater"] != out["date"]


@needs_node
def test_calendar_follows_the_clock_into_a_new_month_at_midnight():
    out = run_driver(clock_calendar_html(None), rollover="current")
    assert out["monthAfter"] != out["monthBefore"]
    assert out["todayAfter"] == [out["expectedAfter"]] == ["1"]


@needs_node
def test_a_month_browsed_on_purpose_is_not_pulled_back_at_midnight():
    out = run_driver(clock_calendar_html(None), rollover="browsed")
    assert out["monthBrowsed"] != out["monthBefore"]
    assert out["monthAfter"] == out["monthBrowsed"]  # still the month they chose
    assert out["todayAfter"] == []  # today (the 1st) is not in the month they are looking at


@needs_node
def test_the_last_scan_day_is_marked_in_its_month_only():
    today = datetime.now().strftime("%Y-%m-%d 08:30:00")
    out = run_driver(clock_calendar_html(today))
    assert out["scanText"] == today
    assert out["scanCells"] == [out["expectedToday"]]
    out_old = run_driver(clock_calendar_html("2001-02-03 04:05:06"))
    assert out_old["scanCells"] == []  # the scan is in another month, so no dot is drawn here


@needs_node
def test_am_pm_conversion_at_the_edges_of_the_day():
    cases = [(0, 0, 0, True), (0, 5, 0, True), (11, 59, 59, True), (12, 0, 0, True), (13, 5, 9, True), (23, 59, 59, True), (0, 5, 0, False), (9, 5, 3, False), (21, 5, 3, False)]
    out = run_driver(clock_calendar_html(None), format=cases)
    assert [(r["time"], r["suffix"]) for r in out["format"]] == [
        ("12:00:00", "AM"), ("12:05:00", "AM"), ("11:59:59", "AM"), ("12:00:00", "PM"), ("01:05:09", "PM"), ("11:59:59", "PM"),
        ("00:05:00", ""), ("09:05:03", ""), ("21:05:03", "")]


@needs_node
def test_the_calendar_always_draws_six_weeks_so_the_panel_never_changes_height():
    assert run_driver(clock_calendar_html(None), format=[[0, 0, 0, True]])["fixed"] == 6  # February 2026 needs only four rows, padded to six
    for week_start in (0, 1):
        out = run_driver(clock_calendar_html(None, week_start=week_start))
        assert out["rowCount"] == 7 + 6 * 7  # seven weekday headers plus six rows of seven cells


@needs_node
def test_twenty_four_hour_mode_has_no_suffix_and_the_week_can_start_on_sunday():
    monday_first = run_driver(clock_calendar_html(None, hour12=False, week_start=1))
    sunday_first = run_driver(clock_calendar_html(None, hour12=False, week_start=0))
    assert monday_first["ampm"] == "" and sunday_first["ampm"] == ""
    assert monday_first["headerCells"][0] == monday_first["mondayAbbrev"] and sunday_first["headerCells"][0] == sunday_first["sundayAbbrev"]
    assert monday_first["headerCells"] != sunday_first["headerCells"]


@needs_node
def test_clicking_a_day_selects_it_and_today_clears_the_selection():
    out = run_driver(clock_calendar_html(None))
    assert out["pickedBefore"] == "none"
    assert out["pickedAfterClick"] != "none" and out["selCells"] == [out["firstRealText"]]
    assert out["pickedAfterToday"] == "none"
