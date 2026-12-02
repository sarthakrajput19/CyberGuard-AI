"""Dataset loading and validation.

Pure pandas, no web or ML dependencies. The API uses it to load the training
file and the dashboard uses the very same code to validate uploaded CSVs, so
"valid" means exactly the same thing everywhere.

Policy: invalid rows are rejected and counted, never silently repaired.
Suspicious but legal rows (for example duplicates) are kept and reported as
warnings.

Optional labels: if the file has a column named like ``label`` (see
:data:`LABEL_COLUMN_NAMES`) it is parsed into 0 = normal and 1 = anomalous. Labels
are never used for training. They exist only so the evaluation module can measure
the model, and only when the labels are trustworthy.
"""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import IO, Union

import numpy as np
import pandas as pd

from .config import FEATURE_COLUMNS, FEATURE_LIMITS, PORT_MAX, PORT_MIN

CsvSource = Union[str, Path, IO[bytes]]

REASON_NOT_NUMERIC = "missing, non-numeric or infinite value"
REASON_NOT_INTEGER = "non-integer value"
REASON_OUT_OF_RANGE = "value outside the allowed range"

#: Column names (case-insensitive) that are treated as ground-truth labels.
LABEL_COLUMN_NAMES: tuple[str, ...] = ("label", "is_anomaly", "anomaly", "target", "class", "attack")
_NORMAL_WORDS = frozenset({"0", "normal", "benign", "false", "no", "n", "clean", "legitimate"})
_ANOMALY_WORDS = frozenset(
    {"1", "anomaly", "anomalous", "attack", "malicious", "true", "yes", "y", "outlier", "abnormal", "threat"}
)

#: Names of the informational checks, in display order. Counts may overlap.
CHECK_LABELS: dict[str, str] = {
    "blank_cells": "Blank (missing) cells in feature columns",
    "text_cells": "Cells holding text instead of a number",
    "infinite_cells": "Infinite values",
    "invalid_port_rows": f"Rows with a port outside {PORT_MIN}-{PORT_MAX}",
    "negative_value_rows": "Rows containing a negative value",
    "non_integer_rows": "Rows containing a non-integer value",
    "duplicate_rows": "Duplicate rows (kept)",
    "failed_exceeds_connections_rows": "Rows where failed_connections > connections (kept)",
}


class DatasetError(ValueError):
    """Raised when a dataset cannot be read or cannot be used."""


@dataclass
class ValidationReport:
    """Outcome of validating a table against the model's feature contract."""

    rows_in: int = 0
    rows_valid: int = 0
    missing_columns: list[str] = field(default_factory=list)
    ignored_columns: list[str] = field(default_factory=list)
    rejected: dict[str, int] = field(default_factory=dict)  # reason -> row count
    warnings: list[str] = field(default_factory=list)
    checks: dict[str, int] = field(default_factory=dict)  # see CHECK_LABELS
    label_column: str | None = None
    label_rows_excluded: int = 0  # valid rows whose label was blank or unrecognised

    @property
    def rows_rejected(self) -> int:
        return self.rows_in - self.rows_valid

    @property
    def is_usable(self) -> bool:
        return not self.missing_columns and self.rows_valid > 0

    def to_dict(self) -> dict:
        data = asdict(self)
        data["rows_rejected"] = self.rows_rejected
        data["is_usable"] = self.is_usable
        return data


def _empty_frame() -> pd.DataFrame:
    return pd.DataFrame({c: pd.Series(dtype="int64") for c in FEATURE_COLUMNS})


def _find_label_column(columns: pd.Index) -> str | None:
    lowered = {str(c).strip().lower(): str(c) for c in columns}
    for name in LABEL_COLUMN_NAMES:
        if name in lowered and lowered[name] not in FEATURE_COLUMNS:
            return lowered[name]
    return None


def parse_labels(series: pd.Series) -> pd.Series:
    """Map a raw label column to ``Int8``: 0 normal, 1 anomalous, ``<NA>`` unknown."""
    numeric = pd.to_numeric(series, errors="coerce")
    is_number = numeric.notna()
    result = pd.Series(pd.NA, index=series.index, dtype="Int8")
    result[is_number & (numeric == 0)] = 0
    result[is_number & (numeric == 1)] = 1
    text = series.where(~is_number & series.notna()).astype("string").str.strip().str.lower()
    result[text.isin(_NORMAL_WORDS).fillna(False).to_numpy(dtype=bool)] = 0
    result[text.isin(_ANOMALY_WORDS).fillna(False).to_numpy(dtype=bool)] = 1
    return result


def _quality_checks(raw: pd.DataFrame, numeric: pd.DataFrame, clean: pd.DataFrame) -> dict[str, int]:
    """Informational counts on the raw feature columns (a row can appear in several)."""
    values = numeric.to_numpy()
    raw_features = raw.loc[:, list(FEATURE_COLUMNS)]
    port = numeric["port"]
    with np.errstate(invalid="ignore"):
        finite = np.isfinite(values)
        negative_rows = int(((values < 0) & finite).any(axis=1).sum())
        non_integer_rows = int((finite.all(axis=1) & (values != np.round(values)).any(axis=1)).sum())
        invalid_port_rows = int((port.notna() & ((port < PORT_MIN) | (port > PORT_MAX))).sum())
    checks = {
        "blank_cells": int(raw_features.isna().sum().sum()),
        "text_cells": int((raw_features.notna() & numeric.isna()).sum().sum()),
        "infinite_cells": int(np.isinf(values).sum()),
        "invalid_port_rows": invalid_port_rows,
        "negative_value_rows": negative_rows,
        "non_integer_rows": non_integer_rows,
        "duplicate_rows": int(clean.duplicated().sum()) if len(clean) else 0,
        "failed_exceeds_connections_rows": (
            int((clean["failed_connections"] > clean["connections"]).sum()) if len(clean) else 0
        ),
    }
    return checks


def validate_labelled(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series | None, ValidationReport]:
    """Return ``(clean_frame, labels_or_None, report)``.

    ``clean_frame`` has exactly ``FEATURE_COLUMNS`` in that order with int64 values.
    ``labels`` (if the file has a label column) is an ``Int8`` series aligned with
    ``clean_frame``: 0 normal, 1 anomalous, ``<NA>`` for blank or unrecognised labels.
    Extra columns are ignored. If required columns are missing the frame is empty
    and the report says which ones.
    """
    if raw.columns.duplicated().any():
        raise DatasetError("The table has duplicate column names.")

    report = ValidationReport(rows_in=len(raw))
    report.missing_columns = [c for c in FEATURE_COLUMNS if c not in raw.columns]
    label_column = _find_label_column(raw.columns)
    report.ignored_columns = [
        str(c) for c in raw.columns if c not in FEATURE_COLUMNS and str(c) != label_column
    ]
    if report.missing_columns:
        return _empty_frame(), None, report

    numeric = (
        raw.loc[:, list(FEATURE_COLUMNS)]
        .apply(pd.to_numeric, errors="coerce")
        .astype("float64")
    )
    values = numeric.to_numpy()
    low = np.array([FEATURE_LIMITS[c][0] for c in FEATURE_COLUMNS], dtype="float64")
    high = np.array([FEATURE_LIMITS[c][1] for c in FEATURE_COLUMNS], dtype="float64")

    with np.errstate(invalid="ignore"):
        not_numeric = ~np.isfinite(values).all(axis=1)
        not_integer = ~not_numeric & (values != np.round(values)).any(axis=1)
        out_of_range = (
            ~not_numeric & ~not_integer & ((values < low) | (values > high)).any(axis=1)
        )
    valid = ~(not_numeric | not_integer | out_of_range)

    for reason, mask in (
        (REASON_NOT_NUMERIC, not_numeric),
        (REASON_NOT_INTEGER, not_integer),
        (REASON_OUT_OF_RANGE, out_of_range),
    ):
        count = int(mask.sum())
        if count:
            report.rejected[reason] = count

    clean = numeric.loc[valid].astype("int64").reset_index(drop=True)
    report.rows_valid = len(clean)
    report.checks = _quality_checks(raw, numeric, clean)

    labels: pd.Series | None = None
    if label_column is not None:
        raw_labels = raw.loc[valid, label_column].reset_index(drop=True)
        labels = parse_labels(raw_labels)
        report.label_column = label_column
        report.label_rows_excluded = int(labels.isna().sum())
        if report.label_rows_excluded:
            odd = raw_labels[labels.isna() & raw_labels.notna()].astype(str).unique()[:5]
            detail = f" (for example: {', '.join(repr(v) for v in odd)})" if len(odd) else ""
            report.warnings.append(
                f"{report.label_rows_excluded} row(s) have a blank or unrecognised value in label "
                f"column '{label_column}'{detail}. They stay in the dataset but are left out of any "
                "evaluation. Use 0/1 or normal/anomaly."
            )

    if report.ignored_columns:
        report.warnings.append(
            "Ignored columns that the model does not use: " + ", ".join(report.ignored_columns)
        )
    if len(clean):
        if report.checks["failed_exceeds_connections_rows"]:
            report.warnings.append(
                f"{report.checks['failed_exceeds_connections_rows']} row(s) have failed_connections "
                "greater than connections. They were kept; check that both columns mean what you expect."
            )
        if report.checks["duplicate_rows"]:
            report.warnings.append(f"{report.checks['duplicate_rows']} duplicate row(s) were kept.")
    return clean, labels, report


def validate_dataframe(raw: pd.DataFrame) -> tuple[pd.DataFrame, ValidationReport]:
    """Like :func:`validate_labelled` but without the labels."""
    clean, _labels, report = validate_labelled(raw)
    return clean, report


def _read_csv(source: CsvSource) -> pd.DataFrame:
    try:
        raw = pd.read_csv(source)
    except FileNotFoundError as exc:
        raise DatasetError(f"Dataset file not found: {source}") from exc
    except OSError as exc:
        raise DatasetError(f"Dataset file could not be opened: {exc}") from exc
    except pd.errors.EmptyDataError as exc:
        raise DatasetError("The CSV file is empty.") from exc
    except (pd.errors.ParserError, UnicodeDecodeError) as exc:
        raise DatasetError(f"The file is not a readable CSV: {exc}") from exc
    raw.columns = [str(c).strip() for c in raw.columns]
    return raw


def load_labelled_csv(source: CsvSource) -> tuple[pd.DataFrame, pd.Series | None, ValidationReport]:
    """Read a CSV from a path or a binary file object, validate it and parse any labels."""
    return validate_labelled(_read_csv(source))


def load_csv(source: CsvSource) -> tuple[pd.DataFrame, ValidationReport]:
    """Read a CSV from a path or a binary file object and validate it."""
    frame, _labels, report = load_labelled_csv(source)
    return frame, report


def _require_usable(report: ValidationReport, min_rows: int) -> None:
    if report.missing_columns:
        raise DatasetError(
            "Dataset is missing required columns: " + ", ".join(report.missing_columns)
        )
    if report.rows_valid < min_rows:
        raise DatasetError(
            f"Dataset has {report.rows_valid} valid row(s) out of {report.rows_in}; "
            f"at least {min_rows} are required."
        )


def load_dataset(source: CsvSource, min_rows: int = 1) -> tuple[pd.DataFrame, ValidationReport]:
    """Like :func:`load_csv` but raises :class:`DatasetError` if the data is unusable."""
    frame, report = load_csv(source)
    _require_usable(report, min_rows)
    return frame, report


def load_labelled_dataset(
    source: CsvSource, min_rows: int = 1
) -> tuple[pd.DataFrame, pd.Series | None, ValidationReport]:
    """Like :func:`load_labelled_csv` but raises :class:`DatasetError` if the data is unusable."""
    frame, labels, report = load_labelled_csv(source)
    _require_usable(report, min_rows)
    return frame, labels, report


def file_sha256(path: Path) -> str:
    """Return the SHA-256 hex digest of a file (used to detect dataset changes)."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()
