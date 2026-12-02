"""Clock and calendar panel.

The panel is a small self-contained HTML page shown in an iframe. The clock and the
calendar run entirely in the browser (JavaScript ``Date``), so:

* the time is the viewer's real system time, nothing is hard-coded,
* the clock ticks every second without Streamlit re-running the script,
* month navigation and day selection never reach the server.

Python only passes in the display preferences and the timestamp of the last dataset scan.
"""

from __future__ import annotations

import html
import json
from datetime import datetime

from .palette import CYAN, EMERALD, THEMES, VIOLET, chart_color, normalize_mode, rgba

PANEL_HEIGHT = 486

WEEK_STARTS = {"Monday": 1, "Sunday": 0}

_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<style>
:root {
  --text: __TEXT__; --muted: __MUTED__; --faint: __FAINT__; --emerald: __EMERALD__; --cyan: __CYAN__; --on: __ON__;
  --surface: __SURFACE__; --alt: __ALT__; --border: __BORDER__;
}
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; overflow: hidden; background: transparent; color: var(--text);
  font-family: Inter, "Segoe UI", system-ui, -apple-system, Roboto, Arial, sans-serif; }
.panel { border: 1.5px solid transparent; border-radius: 14px; padding: 15px 17px 12px;
  background: linear-gradient(var(--surface), var(--surface)) padding-box, linear-gradient(135deg, __EDGE_A__, __EDGE_B__ 48%, __EDGE_C__) border-box;
  box-shadow: 0 0 26px -14px __GLOW__; }
.clock { display: flex; align-items: baseline; gap: 8px; }
.time { font-size: 37px; font-weight: 700; letter-spacing: .01em; line-height: 1.1; font-variant-numeric: tabular-nums; }
.ampm { font-size: 16px; font-weight: 700; color: var(--emerald); min-width: 26px; }
.day { margin-top: 6px; font-size: 14px; color: var(--cyan); font-weight: 600; }
.date { font-size: 13px; color: var(--muted); margin-top: 2px; }
.zone { font-size: 11px; color: var(--faint); margin-top: 2px; min-height: 14px; }
.head { display: flex; align-items: center; justify-content: space-between; gap: 6px;
  margin: 12px 0 8px; padding-top: 11px; border-top: 1px solid var(--border); }
.month { font-size: 14px; font-weight: 600; flex: 1; }
button { background: var(--alt); color: var(--text); border: 1px solid var(--border); border-radius: 6px;
  height: 28px; min-width: 28px; padding: 0 9px; font-size: 13px; cursor: pointer; font-family: inherit;
  transition: border-color .15s ease, background .15s ease; }
button:hover { border-color: var(--emerald); }
button:focus-visible, .cell:focus-visible { outline: 2px solid var(--cyan); outline-offset: 1px; }
.grid { display: grid; grid-template-columns: repeat(7, 1fr); gap: 2px; text-align: center; }
.dow { font-size: 11px; color: var(--faint); padding: 3px 0; font-weight: 600; letter-spacing: .04em; }
.cell { height: 28px; line-height: 26px; font-size: 12.5px; border-radius: 6px; border: 1px solid transparent;
  color: var(--muted); font-variant-numeric: tabular-nums; position: relative; cursor: pointer;
  transition: background .12s ease, color .12s ease; }
.cell:hover { background: var(--alt); color: var(--text); }
.cell.blank { visibility: hidden; cursor: default; }
.cell.sel { border-color: var(--cyan); color: var(--text); }
.cell.today { background: var(--emerald); color: var(--on); font-weight: 700; }
.cell.scan::after { content: ""; position: absolute; left: 50%; bottom: 2px; width: 4px; height: 4px; margin-left: -2px;
  border-radius: 50%; background: var(--cyan); }
.cell.today.scan::after { background: var(--on); }
.foot { margin-top: 9px; padding-top: 8px; border-top: 1px solid var(--border); font-size: 12px; color: var(--muted); line-height: 1.5; }
.foot b { color: var(--text); font-weight: 600; }
.legend { color: var(--faint); font-size: 11px; margin-top: 1px; }
</style>
</head>
<body>
<div class="panel">
  <div class="clock"><div id="time" class="time" role="timer" aria-live="off">--:--:--</div><div id="ampm" class="ampm"></div></div>
  <div id="day" class="day"></div>
  <div id="date" class="date"></div>
  <div id="zone" class="zone"></div>
  <div class="head">
    <button id="prev" type="button" aria-label="Previous month">&lsaquo;</button>
    <div id="month" class="month" aria-live="polite"></div>
    <button id="today" type="button">Today</button>
    <button id="next" type="button" aria-label="Next month">&rsaquo;</button>
  </div>
  <div id="grid" class="grid" role="grid" aria-label="Calendar"></div>
  <div class="foot">Selected: <b id="picked"></b><br>Last dataset scan: <b id="scan"></b>
    <div class="legend">A cyan dot marks the day of the last scan.</div></div>
</div>
<script>
"use strict";
var LAST_SCAN = __LAST_SCAN__;      // "YYYY-MM-DD HH:MM:SS" or null
var HOUR12 = __HOUR12__;            // true: 12-hour clock with AM/PM
var WEEK_START = __WEEK_START__;    // 0 = Sunday, 1 = Monday
var WEEK_ROWS = 6;                  // always draw six weeks so the panel never changes height

// Pure function: weeks of a month as arrays of 7 day numbers (null = blank cell).
function monthMatrix(year, month, weekStart) {
  var first = new Date(year, month, 1);
  var offset = (first.getDay() - weekStart + 7) % 7;
  var days = new Date(year, month + 1, 0).getDate();
  var cells = [], i;
  for (i = 0; i < offset; i++) cells.push(null);
  for (i = 1; i <= days; i++) cells.push(i);
  while (cells.length % 7 !== 0) cells.push(null);
  var weeks = [];
  for (i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7));
  return weeks;
}

// Pure function: pad a month to a fixed number of weeks.
function fixedWeeks(weeks, rows) {
  var out = weeks.slice();
  while (out.length < rows) out.push([null, null, null, null, null, null, null]);
  return out;
}

function pad(n) { return (n < 10 ? "0" : "") + n; }

// Pure function: the clock text and its AM/PM suffix for a Date.
function formatClock(date, hour12) {
  var h = date.getHours(), suffix = "";
  if (hour12) { suffix = h >= 12 ? "PM" : "AM"; h = h % 12; if (h === 0) h = 12; }
  return { time: pad(h) + ":" + pad(date.getMinutes()) + ":" + pad(date.getSeconds()), suffix: suffix };
}

function scanParts() {
  if (!LAST_SCAN) return null;
  var m = /^(\\d{4})-(\\d{2})-(\\d{2})/.exec(LAST_SCAN);
  return m ? { y: +m[1], m: +m[2] - 1, d: +m[3] } : null;
}

if (typeof document !== "undefined") {
  var viewYear, viewMonth, shownDay = "", shownYear = null, shownMonth = null, picked = null;

  function pickedText() {
    if (!picked) return "none";
    return new Date(picked.y, picked.m, picked.d).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  }

  function renderClock() {
    var now = new Date(), parts = formatClock(now, HOUR12);
    document.getElementById("time").textContent = parts.time;
    document.getElementById("ampm").textContent = parts.suffix;
    var key = now.getFullYear() + "-" + now.getMonth() + "-" + now.getDate();
    if (key !== shownDay) {            // first run, and again after midnight
      // A viewer who was looking at the month that just ended follows the clock into the new month.
      // Someone who browsed to another month on purpose stays where they are.
      if (shownYear !== null && viewYear === shownYear && viewMonth === shownMonth) {
        viewYear = now.getFullYear(); viewMonth = now.getMonth();
      }
      shownYear = now.getFullYear(); shownMonth = now.getMonth();
      shownDay = key;
      document.getElementById("day").textContent = now.toLocaleDateString(undefined, { weekday: "long" });
      document.getElementById("date").textContent = now.toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" });
      var zone = "";
      try { zone = Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch (e) {}
      document.getElementById("zone").textContent = zone;
      renderCalendar();
    }
  }

  function renderCalendar() {
    var now = new Date(), scan = scanParts();
    var grid = document.getElementById("grid");
    while (grid.firstChild) grid.removeChild(grid.firstChild);
    document.getElementById("month").textContent =
      new Date(viewYear, viewMonth, 1).toLocaleDateString(undefined, { month: "long", year: "numeric" });
    document.getElementById("picked").textContent = pickedText();
    var d, row, col, el;
    for (d = 0; d < 7; d++) {
      el = document.createElement("div");
      el.className = "dow"; el.setAttribute("role", "columnheader");
      el.textContent = new Date(2024, 0, 1 + d + (WEEK_START - 1)).toLocaleDateString(undefined, { weekday: "short" }).slice(0, 2);
      grid.appendChild(el);
    }
    var weeks = fixedWeeks(monthMatrix(viewYear, viewMonth, WEEK_START), WEEK_ROWS);
    for (row = 0; row < weeks.length; row++) {
      for (col = 0; col < 7; col++) {
        var day = weeks[row][col];
        el = document.createElement("div");
        el.setAttribute("role", "gridcell");
        if (day === null) { el.className = "cell blank"; el.textContent = "."; }
        else {
          el.className = "cell"; el.textContent = String(day);
          if (viewYear === now.getFullYear() && viewMonth === now.getMonth() && day === now.getDate()) {
            el.className += " today"; el.setAttribute("aria-current", "date");
          }
          if (scan && scan.y === viewYear && scan.m === viewMonth && scan.d === day) el.className += " scan";
          if (picked && picked.y === viewYear && picked.m === viewMonth && picked.d === day) el.className += " sel";
          el.addEventListener("click", pickDay.bind(null, day));
        }
        grid.appendChild(el);
      }
    }
  }

  function pickDay(day) {
    picked = { y: viewYear, m: viewMonth, d: day };
    renderCalendar();
  }

  function shiftMonth(delta) {
    var d = new Date(viewYear, viewMonth + delta, 1);
    viewYear = d.getFullYear(); viewMonth = d.getMonth();
    renderCalendar();
  }

  function tick() {
    renderClock();
    setTimeout(tick, 1000 - (Date.now() % 1000) + 5);   // stay aligned with the system clock
  }

  (function start() {
    var now = new Date();
    viewYear = now.getFullYear(); viewMonth = now.getMonth();
    document.getElementById("scan").textContent = LAST_SCAN || "No scan in this session";
    document.getElementById("prev").addEventListener("click", function () { shiftMonth(-1); });
    document.getElementById("next").addEventListener("click", function () { shiftMonth(1); });
    document.getElementById("today").addEventListener("click", function () {
      var n = new Date(); viewYear = n.getFullYear(); viewMonth = n.getMonth(); picked = null; renderCalendar();
    });
    tick();
  })();
}
</script>
</body>
</html>
"""


def clock_calendar_html(last_scan: datetime | str | None = None, hour12: bool = True, week_start: int = 1, mode: str = "dark") -> str:
    """Return the full HTML document for the clock and calendar panel.

    ``last_scan`` is shown as text and marked on the calendar when it is a ``datetime`` or a
    ``"YYYY-MM-DD HH:MM:SS"`` string; ``None`` means no scan yet. ``hour12`` selects the
    12-hour clock with AM/PM, ``week_start`` is 1 for Monday or 0 for Sunday and ``mode`` is
    ``"dark"`` or ``"light"``.
    """
    if isinstance(last_scan, datetime):
        last_scan = last_scan.strftime("%Y-%m-%d %H:%M:%S")
    if week_start not in (0, 1):
        raise ValueError("week_start must be 0 (Sunday) or 1 (Monday)")
    # json.dumps gives a valid JS literal; escaping "<" prevents a stray "</script>" from ending the block.
    scan_literal = json.dumps(last_scan).replace("<", "\\u003c")
    mode = normalize_mode(mode)
    theme = THEMES[mode]
    replacements = {
        "__LAST_SCAN__": scan_literal,
        "__HOUR12__": "true" if hour12 else "false",
        "__WEEK_START__": str(week_start),
        "__TEXT__": theme.text,
        "__MUTED__": theme.muted,
        "__FAINT__": theme.faint,
        "__EMERALD__": theme.emerald,
        "__CYAN__": theme.cyan,
        "__ON__": theme.on_accent,
        "__SURFACE__": theme.surface,
        "__ALT__": theme.alt,
        "__BORDER__": theme.border,
        "__EDGE_A__": rgba(chart_color(EMERALD, mode), 0.75),
        "__EDGE_B__": rgba(chart_color(CYAN, mode), 0.45),
        "__EDGE_C__": rgba(chart_color(VIOLET, mode), 0.6),
        "__GLOW__": rgba(chart_color(EMERALD, mode), 0.5 if mode == "dark" else 0.28),
    }
    page = _TEMPLATE
    for token, value in replacements.items():
        page = page.replace(token, value)
    return page


def embed_html(document: str, height: int = PANEL_HEIGHT) -> bool:
    """Show an HTML document in an iframe. Returns ``False`` if this Streamlit cannot.

    ``st.iframe`` is the current API (the older ``st.components.v1.html`` was deprecated
    and scheduled for removal), so it is tried first, with the old call as a fallback.
    """
    import streamlit as st

    iframe = getattr(st, "iframe", None)
    if callable(iframe):
        iframe(document, height=height)
        return True
    try:
        from streamlit.components.v1 import html as legacy_html
    except ImportError:
        return False
    legacy_html(document, height=height)
    return True


def fallback_clock_markup(now: datetime | None = None, hour12: bool = True) -> str:
    """Static HTML used only when no iframe API exists (shows the server time at render)."""
    now = now or datetime.now()
    clock = now.strftime("%I:%M:%S %p") if hour12 else now.strftime("%H:%M:%S")
    return (
        f"<div class='panel'><div style='font-size:28px;font-weight:700;color:var(--text)'>{html.escape(clock)}</div>"
        f"<div style='color:var(--cyan);font-weight:600'>{html.escape(now.strftime('%A'))}</div>"
        f"<div style='color:var(--muted)'>{html.escape(now.strftime('%d %B %Y'))}</div>"
        f"<div style='color:var(--faint);font-size:12px;margin-top:6px'>Live clock unavailable in this Streamlit version.</div></div>"
    )


__all__ = ["PANEL_HEIGHT", "WEEK_STARTS", "clock_calendar_html", "embed_html", "fallback_clock_markup"]
