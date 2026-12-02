// Test driver for frontend/widgets.py (run by tests/test_widgets.py, never shipped to users).
// Reads the generated HTML from stdin, runs its <script> in a sandbox with a minimal fake DOM and
// a controllable clock, and prints a JSON report. Node 18+ is enough; there are no dependencies.
"use strict";
const vm = require("vm");

let input = "";
process.stdin.on("data", (c) => (input += c));
process.stdin.on("end", () => {
  const match = /<script>([\s\S]*?)<\/script>/.exec(input);
  if (!match) { console.log(JSON.stringify({ error: "no script" })); return; }
  const script = match[1];
  const request = JSON.parse(process.argv[2] || "{}");

  class El {
    constructor(tag) { this.tag = tag; this.children = []; this.className = ""; this.textContent = ""; this.attrs = {}; this.handlers = {}; }
    get firstChild() { return this.children[0] || null; }
    appendChild(c) { this.children.push(c); return c; }
    removeChild(c) { this.children.splice(this.children.indexOf(c), 1); return c; }
    setAttribute(k, v) { this.attrs[k] = v; }
    addEventListener(name, fn) { this.handlers[name] = fn; }
  }
  const byId = {};
  const document = {
    getElementById: (id) => (byId[id] = byId[id] || new El("div")),
    createElement: (tag) => new El(tag),
  };

  const RealDate = Date;
  let offsetMs = 0;
  class FakeDate extends RealDate {
    constructor(...args) { if (args.length === 0) super(RealDate.now() + offsetMs); else super(...args); }
    static now() { return RealDate.now() + offsetMs; }
  }

  const timers = [];
  const context = vm.createContext({
    document, Date: FakeDate, Intl, console,
    setTimeout: (fn, ms) => { timers.push({ fn, ms }); return timers.length; },
  });

  // Optionally pin LAST_SCAN so the dot logic can be exercised for a chosen day.
  const source = request.lastScan === undefined ? script : script.replace(/var LAST_SCAN = [^;]*;/, "var LAST_SCAN = " + JSON.stringify(request.lastScan) + ";");
  vm.runInContext(source, context);

  const out = {};
  const todays = () => byId["grid"].children.filter((c) => /\btoday\b/.test(c.className)).map((c) => c.textContent);
  const scans = () => byId["grid"].children.filter((c) => /\bscan\b/.test(c.className)).map((c) => c.textContent);

  if (request.format) {
    out.format = request.format.map(([h, m, sec, hour12]) => vm.runInContext(`formatClock(new Date(2024, 0, 1, ${h}, ${m}, ${sec}), ${hour12})`, context));
    out.fixed = vm.runInContext("fixedWeeks(monthMatrix(2026, 1, 1), 6).length", context);
    return void console.log(JSON.stringify(out));
  }

  if (request.matrix) {
    out.matrix = request.matrix.map(([y, m, ws]) => vm.runInContext(`monthMatrix(${y}, ${m}, ${ws})`, context));
    return void console.log(JSON.stringify(out));
  }

  if (request.rollover) {
    // Jump to just after midnight at the start of next month, for a viewer on the current month
    // (stays) and for a viewer who browsed one month back on purpose (must not be pulled back).
    const first = new RealDate(new FakeDate().getFullYear(), new FakeDate().getMonth() + 1, 1, 0, 0, 30);
    out.monthBefore = byId["month"].textContent;
    if (request.rollover === "browsed") byId["prev"].handlers.click();
    out.monthBrowsed = byId["month"].textContent;
    offsetMs += first.getTime() - RealDate.now();
    timers[timers.length - 1].fn();
    out.monthAfter = byId["month"].textContent;
    out.todayAfter = todays();
    out.expectedAfter = String(new FakeDate().getDate());
    return void console.log(JSON.stringify(out));
  }

  out.time = byId["time"].textContent;
  out.ampm = byId["ampm"].textContent;
  out.pickedBefore = byId["picked"].textContent;
  out.rowCount = byId["grid"].children.length;
  out.day = byId["day"].textContent;
  out.date = byId["date"].textContent;
  out.month = byId["month"].textContent;
  out.scanText = byId["scan"].textContent;
  out.todayCells = todays();
  out.scanCells = scans();
  out.expectedToday = String(new FakeDate().getDate());
  out.expectedDay = new FakeDate().toLocaleDateString(undefined, { weekday: "long" });
  out.nextScheduledMs = timers.length ? timers[timers.length - 1].ms : null;
  out.headerCells = byId["grid"].children.slice(0, 7).map((c) => c.textContent);
  out.mondayAbbrev = new FakeDate(2024, 0, 1).toLocaleDateString(undefined, { weekday: "short" }).slice(0, 2);
  out.sundayAbbrev = new FakeDate(2023, 11, 31).toLocaleDateString(undefined, { weekday: "short" }).slice(0, 2);

  // Selecting a day: click the first real cell and check the selection text and class.
  const firstReal = byId["grid"].children.slice(7).find((c) => !/\bblank\b/.test(c.className));
  firstReal.handlers.click();
  out.pickedAfterClick = byId["picked"].textContent;
  out.selCells = byId["grid"].children.filter((c) => /\bsel\b/.test(c.className)).map((c) => c.textContent);
  out.firstRealText = firstReal.textContent;

  byId["next"].handlers.click();
  out.monthAfterNext = byId["month"].textContent;
  out.todayAfterNext = todays();
  byId["prev"].handlers.click();
  byId["prev"].handlers.click();
  out.monthAfterPrev = byId["month"].textContent;
  byId["today"].handlers.click();
  out.monthAfterToday = byId["month"].textContent;
  out.pickedAfterToday = byId["picked"].textContent;
  out.todayAfterToday = todays();

  // Two days later: the tick must refresh the day, the date and the highlighted cell without a reload.
  offsetMs += 2 * 86400000;
  timers[timers.length - 1].fn();
  out.dayLater = byId["day"].textContent;
  out.dateLater = byId["date"].textContent;
  out.todayLater = todays();
  out.expectedLater = String(new FakeDate().getDate());
  console.log(JSON.stringify(out));
});
