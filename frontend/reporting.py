"""Build the Markdown analysis report (pure Python, no Streamlit).

Takes plain data so it can be tested without a browser. Nothing is invented: a section
without data says so instead of showing a placeholder number.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

import pandas as pd

from backend.config import SEVERITY_HIGH_FAILED, SEVERITY_MEDIUM_FAILED
from backend.dataset import CHECK_LABELS, ValidationReport

from .analysis import NUMERIC_FEATURES, format_bytes, format_utc, port_label

EXPLANATIONS: tuple[str, ...] = (
    "The model is an unsupervised Isolation Forest. It marks records that are statistically unusual "
    "compared with the training data. Unusual is not the same as malicious.",
    "anomaly_score is a relative ranking (below 0 is flagged, lower is more isolated). It is not a "
    "probability and not a confidence level, so no percentage confidence is reported.",
    f"Rule-based severity is a separate threshold on failed_connections ({SEVERITY_HIGH_FAILED} or more is "
    f"High, {SEVERITY_MEDIUM_FAILED} to {SEVERITY_HIGH_FAILED - 1} is Medium, otherwise Low). It does not "
    "come from the model and the two can disagree.",
    "With contamination set to c, about c of the training data is flagged by construction. If the scanned "
    "data is the training data, the flag count reflects that setting, not detection ability.",
    "Live network figures come from the operating system's socket table and interface counters. No "
    "packets are captured, and live data is not scored by the model because bytes per connection and "
    "failed connections cannot be measured that way.",
)


def _table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    lines += ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return lines + [""]


def _percent(value: float | None) -> str:
    return "undefined" if value is None else f"{value:.1%}"


def _dataset_section(label: str, report: ValidationReport) -> list[str]:
    lines = ["## 1. Dataset", ""]
    lines += _table(
        ["Item", "Value"],
        [
            ("Source", label),
            ("Rows read", f"{report.rows_in:,}"),
            ("Valid rows", f"{report.rows_valid:,}"),
            ("Rejected rows", f"{report.rows_rejected:,}"),
            ("Label column", report.label_column or "none (true accuracy cannot be established)"),
        ],
    )
    if report.rejected:
        lines += ["Rejected rows by reason:", ""]
        lines += [f"- {count:,} row(s): {reason}" for reason, count in report.rejected.items()]
        lines.append("")
    if report.checks:
        lines += ["Data quality checks (a row can appear in more than one):", ""]
        lines += _table(["Check", "Count"], [(CHECK_LABELS.get(k, k), f"{v:,}") for k, v in report.checks.items()])
    lines += [f"- Warning: {warning}" for warning in report.warnings]
    if report.warnings:
        lines.append("")
    return lines


def _model_section(model: Mapping[str, Any] | None) -> list[str]:
    lines = ["## 2. Model", ""]
    if not model or not model.get("ready"):
        return lines + ["Model information was not available (API offline or model not trained).", ""]
    lines += _table(
        ["Item", "Value"],
        [
            ("Algorithm", "Isolation Forest (unsupervised, scikit-learn)"),
            ("Features", ", ".join(model["features"])),
            ("Trained at", format_utc(str(model["trained_at"]))),
            ("Training rows", f"{model['training_rows']:,}"),
            ("Contamination", model["contamination"]),
            ("Trees", model["n_estimators"]),
            ("Random seed", model["random_state"]),
            ("Preprocessing", model.get("preprocessing") or "none"),
            ("scikit-learn", model["sklearn_version"]),
            ("Training file SHA-256", model["dataset_sha256"]),
        ],
    )
    return lines


def _scan_sections(scan: pd.DataFrame | None, scanned_at: str | None, scan_label: str | None) -> list[str]:
    lines = ["## 3. Prediction summary", ""]
    if scan is None or scan.empty:
        return lines + ["No scan has been run for this dataset in this session.", "", "## 4. Anomaly statistics", "", "Not available without a scan.", ""]
    flagged = scan[scan["is_anomaly"]]
    total, count = len(scan), len(flagged)
    lines += _table(
        ["Item", "Value"],
        [
            ("Scan date and time", scanned_at or "unknown"),
            ("Scanned dataset", scan_label or "unknown"),
            ("Records scanned", f"{total:,}"),
            ("Flagged as anomalous by the model", f"{count:,} ({count / total:.1%})"),
            ("Not flagged", f"{total - count:,}"),
        ],
    )
    severity = flagged["rule_severity"].value_counts()
    lines += ["Rule-based severity of the flagged records (separate from the model):", ""]
    lines += _table(["Severity", "Flagged records"], [(lvl, int(severity.get(lvl, 0))) for lvl in ("High", "Medium", "Low")])

    lines += ["## 4. Anomaly statistics", ""]
    if flagged.empty:
        return lines + ["The scan flagged no records.", ""]
    stats = [
        ("Lowest anomaly score (most isolated)", f"{flagged['anomaly_score'].min():.4f}"),
        ("Median score of flagged records", f"{flagged['anomaly_score'].median():.4f}"),
        ("Median score of all records", f"{scan['anomaly_score'].median():.4f}"),
    ]
    lines += _table(["Statistic", "Value"], stats)
    top_ports = flagged["port"].value_counts().head(5)
    lines += ["Most frequent ports among flagged records:", ""]
    lines += _table(["Port", "Flagged records"], [(port_label(int(p)), int(n)) for p, n in top_ports.items()])
    return lines


def _evaluation_section(evaluation: Mapping[str, Any] | None) -> list[str]:
    lines = ["## 5. Model evaluation", ""]
    if not evaluation:
        return lines + [
            "Not run in this session. Without ground-truth labels, true accuracy cannot be established "
            "and no accuracy, precision, recall or F1 is reported.",
            "",
        ]
    lines += [evaluation["conclusion"], ""]
    labels = evaluation["labels"]
    lines += _table(
        ["Item", "Value"],
        [
            ("Evaluated dataset", f"{evaluation['source']} ({evaluation['rows']:,} rows)"),
            ("Labels", f"{labels['normal']:,} normal, {labels['anomalous']:,} anomalous" if labels["present"] else "none"),
        ],
    )
    check = evaluation.get("unsupervised_check")
    if check:
        lines += [
            "Unsupervised stability check (train on 80 %, flag-rate on the unseen 20 %):",
            "",
        ]
        lines += _table(
            ["Item", "Value"],
            [
                ("Expected flag rate (contamination)", _percent(check["expected_flag_rate"])),
                ("Flag rate on unseen rows", _percent(check["holdout_flag_rate"])),
                ("Normal range for this sample size", f"{_percent(check['expected_range'][0])} to {_percent(check['expected_range'][1])}"),
            ],
        )
        lines += [check["note"], ""]
    sup = evaluation.get("supervised")
    if sup:
        tuned, current = sup["test_tuned"], sup["test_current"]
        lines += [f"Held-out test split ({sup['split']['test']:,} rows). Anomaly is the positive class:", ""]
        lines += _table(
            ["Metric", "Current setting", "Tuned on validation"],
            [
                ("Contamination", current["contamination"], tuned["contamination"]),
                ("Preprocessing", current["preprocessing"], tuned["preprocessing"]),
                ("Precision", _percent(current["precision"]), _percent(tuned["precision"])),
                ("Recall", _percent(current["recall"]), _percent(tuned["recall"])),
                ("F1-score", _percent(current["f1"]), _percent(tuned["f1"])),
                ("Accuracy", _percent(current["accuracy"]), _percent(tuned["accuracy"])),
                ("Majority-class baseline accuracy", _percent(current["majority_baseline_accuracy"]), _percent(tuned["majority_baseline_accuracy"])),
            ],
        )
        cm = tuned["confusion_matrix"]
        lines += [
            f"Confusion matrix (tuned): TN {cm['tn']}, FP {cm['fp']}, FN {cm['fn']}, TP {cm['tp']}.",
            "",
        ]
        lines += [f"- Warning: {w}" for w in sup["warnings"]]
        if sup["warnings"]:
            lines.append("")
    return lines


def _live_section(snapshot: Mapping[str, Any] | None, collected_at: str | None) -> list[str]:
    lines = ["## 6. Live network (operating system data)", ""]
    if not snapshot:
        return lines + ["No live snapshot was taken in this session.", ""]
    summary = snapshot["summary"]
    rows: list[tuple[str, Any]] = [
        ("Snapshot time", collected_at or snapshot["collected_at"]),
        ("Source", snapshot["source"]),
        ("Active TCP (ESTABLISHED)", f"{summary['active_tcp']:,}"),
        ("Listening TCP", f"{summary['listening_tcp']:,}"),
        ("Other TCP states", f"{summary['transitional_tcp']:,}"),
        ("UDP sockets", f"{summary['udp_sockets']:,}"),
    ]
    totals = snapshot.get("interface_totals")
    if totals:
        rows += [
            ("Bytes sent since boot (all interfaces)", format_bytes(totals["bytes_sent"])),
            ("Bytes received since boot (all interfaces)", format_bytes(totals["bytes_received"])),
        ]
    lines += _table(["Item", "Value"], rows)
    lines += ["Interface counters are system-wide. They are not per-connection traffic.", ""]
    return lines


def build_summary_markdown(
    *,
    dataset_label: str,
    report: ValidationReport,
    model: Mapping[str, Any] | None,
    scan: pd.DataFrame | None,
    scanned_at: str | None = None,
    scan_label: str | None = None,
    evaluation: Mapping[str, Any] | None = None,
    snapshot: Mapping[str, Any] | None = None,
    snapshot_time: str | None = None,
    generated_at: datetime | None = None,
) -> str:
    """Return the full report as Markdown."""
    generated = (generated_at or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")
    lines = ["# CyberGuard AI: analysis report", "", f"Generated: {generated} (local time)", ""]
    lines += _dataset_section(dataset_label, report)
    lines += _model_section(model)
    lines += _scan_sections(scan, scanned_at, scan_label)
    lines += _evaluation_section(evaluation)
    lines += _live_section(snapshot, snapshot_time)
    lines += ["## 7. How to read this report", ""]
    lines += [f"- {text}" for text in EXPLANATIONS]
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------------------
# The four focused reports on the Reports page
# ---------------------------------------------------------------------------


def _renumber(lines: list[str]) -> list[str]:
    """Number the ``## N. Title`` headings 1, 2, 3 in order (the shared sections carry fixed numbers)."""
    count = 0
    out = []
    for line in lines:
        match = re.match(r"^## \d+\. (.*)$", line)
        if match:
            count += 1
            line = f"## {count}. {match.group(1)}"
        out.append(line)
    return out


def _title(title: str, generated_at: datetime | None) -> list[str]:
    stamp = (generated_at or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")
    return [f"# CyberGuard AI: {title}", "", f"Generated: {stamp} (local time)", ""]


def _finish(lines: list[str]) -> str:
    return "\n".join(_renumber(lines)).rstrip() + "\n"


def build_dataset_report(*, dataset_label: str, report: ValidationReport, data: pd.DataFrame, generated_at: datetime | None = None) -> str:
    """Dataset summary: where the data came from, how clean it is, and what the values look like."""
    lines = _title("dataset summary report", generated_at) + _dataset_section(dataset_label, report)
    lines += ["## 2. Feature statistics", ""]
    stats = data[list(NUMERIC_FEATURES)].agg(["min", "median", "mean", "max"]).T
    lines += _table(
        ["Feature", "Min", "Median", "Mean", "Max"],
        [(name, f"{row['min']:,.0f}", f"{row['median']:,.0f}", f"{row['mean']:,.1f}", f"{row['max']:,.0f}") for name, row in stats.iterrows()],
    )
    lines += ["## 3. Busiest ports", ""]
    top = data.groupby("port")["connections"].sum().sort_values(ascending=False).head(5)
    lines += _table(["Port", "Total connections"], [(port_label(int(port)), f"{int(total):,}") for port, total in top.items()])
    lines += ["## 4. How to read this report", ""]
    lines += [
        "- The file holds records of past traffic, one row per destination port. It has no timestamps, so nothing here is a time series.",
        "- These are statistics of the file, not live measurements of this computer.",
    ]
    return _finish(lines)


def build_detection_report(
    *,
    dataset_label: str,
    model: Mapping[str, Any] | None,
    scan: pd.DataFrame | None,
    scanned_at: str | None,
    scan_label: str | None,
    evaluation: Mapping[str, Any] | None,
    generated_at: datetime | None = None,
) -> str:
    """Anomaly detection report: the model, the latest scan and the evaluation (if one was run)."""
    lines = _title("anomaly detection report", generated_at) + [f"Dataset: {dataset_label}", ""]
    lines += _model_section(model) + _scan_sections(scan, scanned_at, scan_label) + _evaluation_section(evaluation)
    lines += ["## 6. How to read this report", ""] + [f"- {text}" for text in EXPLANATIONS[:4]]
    return _finish(lines)


def build_threat_report(
    *,
    dataset_label: str,
    scan: pd.DataFrame | None,
    scanned_at: str | None,
    generated_at: datetime | None = None,
) -> str:
    """Threat analysis report: flagged records, their rule-based severity and the most isolated ones."""
    lines = _title("threat analysis report", generated_at) + [f"Dataset: {dataset_label}", ""]
    if scan is None or scan.empty:
        lines += ["## 1. Flagged records", "", "No scan has been run for this dataset in this session, so there is nothing to analyse.", ""]
    else:
        flagged = scan[scan["is_anomaly"]].sort_values("anomaly_score")
        lines += ["## 1. Flagged records", ""]
        lines += _table(
            ["Item", "Value"],
            [
                ("Scan date and time", scanned_at or "unknown"),
                ("Records scanned", f"{len(scan):,}"),
                ("Flagged by the model", f"{len(flagged):,} ({len(flagged) / len(scan):.1%})"),
            ],
        )
        counts = flagged["rule_severity"].value_counts()
        lines += ["## 2. Rule-based severity of flagged records", ""]
        lines += _table(["Severity", "Flagged records"], [(level, int(counts.get(level, 0))) for level in ("High", "Medium", "Low")])
        if flagged.empty:
            lines += ["The scan flagged no records.", ""]
        else:
            lines += ["## 3. Ports with the most flagged records", ""]
            lines += _table(["Port", "Flagged records"], [(port_label(int(p)), int(n)) for p, n in flagged["port"].value_counts().head(5).items()])
            lines += ["## 4. Ten most isolated flagged records", ""]
            lines += _table(
                ["Port", "Connections", "Failed", "Bytes sent", "Bytes received", "Anomaly score", "Rule severity"],
                [
                    (port_label(int(r["port"])), f"{int(r['connections']):,}", f"{int(r['failed_connections']):,}", format_bytes(r["bytes_sent"]),
                     format_bytes(r["bytes_received"]), f"{r['anomaly_score']:.4f}", r["rule_severity"])
                    for r in flagged.head(10).to_dict("records")
                ],
            )
    lines += ["## 5. How to read this report", ""]
    lines += [
        "- A model flag means a record is statistically unusual. It is not a confirmed attack.",
        f"- Rule severity is a fixed threshold on failed connections ({SEVERITY_HIGH_FAILED} or more is High, "
        f"{SEVERITY_MEDIUM_FAILED} to {SEVERITY_HIGH_FAILED - 1} is Medium). It is separate from the model and can disagree with it.",
        "- The dataset has no timestamps, so no event time is reported. The scan time is when the scan was run.",
    ]
    return _finish(lines)


def build_network_report(
    *,
    snapshot: Mapping[str, Any] | None,
    snapshot_time: str | None,
    history: Sequence[Mapping[str, Any]] | None = None,
    generated_at: datetime | None = None,
) -> str:
    """Network monitoring report: the latest real snapshot and the readings collected in this session."""
    lines = _title("network monitoring report", generated_at) + _live_section(snapshot, snapshot_time)
    if snapshot:
        states = snapshot.get("tcp_state_counts") or {}
        if states:
            lines += ["## 2. TCP connection states", ""]
            lines += _table(["State", "Sockets"], [(state, f"{count:,}") for state, count in sorted(states.items(), key=lambda kv: -kv[1])])
    frame = pd.DataFrame(list(history or []))
    lines += ["## 3. Readings collected in this session", ""]
    if frame.empty:
        lines += ["No readings were collected.", ""]
    else:
        rows: list[tuple[str, Any]] = [("Readings", f"{len(frame):,}"), ("First reading", str(frame["Time"].iloc[0])), ("Last reading", str(frame["Time"].iloc[-1]))]
        for column in ("Upload (KB/s)", "Download (KB/s)"):
            values = frame[column].dropna() if column in frame else pd.Series(dtype=float)
            rows.append((f"{column}, average and peak", f"{values.mean():.1f} and {values.max():.1f}" if len(values) else "undefined (needs two readings)"))
        lines += _table(["Item", "Value"], rows)
    lines += ["## 4. How to read this report", ""]
    lines += [f"- {EXPLANATIONS[4]}", "- Rates are computed between two real readings. A single reading has no rate."]
    return _finish(lines)
