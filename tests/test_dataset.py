"""Dataset loading and validation."""

from __future__ import annotations

import io

import pandas as pd
import pytest

from backend.config import FEATURE_COLUMNS
from backend.dataset import (
    CHECK_LABELS,
    REASON_NOT_INTEGER,
    REASON_NOT_NUMERIC,
    REASON_OUT_OF_RANGE,
    DatasetError,
    file_sha256,
    load_csv,
    load_dataset,
    load_labelled_csv,
    parse_labels,
    validate_dataframe,
    validate_labelled,
)

HEADER = "port,connections,bytes_sent,bytes_received,failed_connections\n"


def test_valid_csv_loads_with_exact_feature_order(dataset_file):
    frame, report = load_csv(dataset_file)
    assert list(frame.columns) == list(FEATURE_COLUMNS)
    assert report.is_usable and report.rows_rejected == 0
    assert report.rows_valid == len(frame) == 120
    assert all(str(dtype) == "int64" for dtype in frame.dtypes)


def test_extra_columns_are_ignored_and_reported():
    csv = "note,port,connections,bytes_sent,bytes_received,failed_connections\nx,80,1,2,3,0\n"
    frame, report = load_csv(io.BytesIO(csv.encode()))
    assert list(frame.columns) == list(FEATURE_COLUMNS)
    assert report.ignored_columns == ["note"]
    assert any("note" in w for w in report.warnings)


def test_column_order_in_file_does_not_matter():
    csv = "failed_connections,bytes_received,bytes_sent,connections,port\n0,3,2,1,80\n"
    frame, _ = load_csv(io.BytesIO(csv.encode()))
    assert frame.iloc[0].to_dict() == {
        "port": 80, "connections": 1, "bytes_sent": 2, "bytes_received": 3, "failed_connections": 0
    }
    assert list(frame.columns) == list(FEATURE_COLUMNS)


def test_header_whitespace_is_stripped():
    csv = " port , connections ,bytes_sent,bytes_received,failed_connections\n80,1,2,3,0\n"
    _, report = load_csv(io.BytesIO(csv.encode()))
    assert report.is_usable


def test_missing_columns_are_reported_and_load_dataset_raises(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("port,connections\n80,1\n")
    _, report = load_csv(path)
    assert report.missing_columns == ["bytes_sent", "bytes_received", "failed_connections"]
    assert not report.is_usable
    with pytest.raises(DatasetError, match="missing required columns"):
        load_dataset(path)


def test_invalid_rows_are_rejected_and_counted_by_reason():
    csv = HEADER + "\n".join(
        [
            "443,10,100,200,0",  # valid
            "abc,1,1,1,1",  # not numeric
            "80,,1,1,1",  # missing value
            "80,inf,1,1,1",  # infinite
            "80,1.5,1,1,1",  # not an integer
            "0,1,1,1,1",  # port out of range
            "80,-5,1,1,1",  # negative
            "70000,1,1,1,1",  # port too large
            "22,2,3,4,5",  # valid
        ]
    )
    frame, report = load_csv(io.BytesIO(csv.encode()))
    assert report.rows_in == 9 and report.rows_valid == 2 and len(frame) == 2
    assert report.rejected == {
        REASON_NOT_NUMERIC: 3,
        REASON_NOT_INTEGER: 1,
        REASON_OUT_OF_RANGE: 3,
    }
    assert sum(report.rejected.values()) == report.rows_rejected == 7


def test_integral_floats_are_accepted():
    csv = HEADER + "443,10.0,4500.0,8200.0,2.0\n"
    frame, report = load_csv(io.BytesIO(csv.encode()))
    assert report.rows_valid == 1 and frame.iloc[0]["bytes_sent"] == 4500


def test_suspicious_rows_are_kept_with_warnings():
    csv = HEADER + "80,2,3,4,5\n80,2,3,4,5\n"
    frame, report = load_csv(io.BytesIO(csv.encode()))
    assert len(frame) == 2
    assert any("failed_connections greater than connections" in w for w in report.warnings)
    assert any("duplicate" in w for w in report.warnings)


def test_duplicate_column_names_raise():
    raw = pd.DataFrame([[1, 2]], columns=["port", "port"])
    with pytest.raises(DatasetError, match="duplicate column"):
        validate_dataframe(raw)


def test_missing_file_and_empty_file_raise_dataset_error(tmp_path):
    with pytest.raises(DatasetError, match="not found"):
        load_csv(tmp_path / "nope.csv")
    empty = tmp_path / "empty.csv"
    empty.write_text("")
    with pytest.raises(DatasetError, match="empty"):
        load_csv(empty)


def test_binary_garbage_raises_dataset_error():
    with pytest.raises(DatasetError):
        load_csv(io.BytesIO(b"\x00\x01\x02\xff\xfe\xfd"))


def test_load_dataset_enforces_minimum_rows(tmp_path):
    path = tmp_path / "small.csv"
    path.write_text(HEADER + "80,1,2,3,0\n")
    with pytest.raises(DatasetError, match="at least 10"):
        load_dataset(path, min_rows=10)


def test_sha256_is_stable_and_content_sensitive(tmp_path):
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    a.write_text("x")
    b.write_text("y")
    assert file_sha256(a) == file_sha256(a)
    assert file_sha256(a) != file_sha256(b)


# ------------------------------------------------------------------ labels
def test_parse_labels_maps_numbers_and_words_and_leaves_the_rest_unknown():
    raw = pd.Series([0, 1, "0", "1", "Normal", "ATTACK", " benign ", "malicious", "", None, "maybe", 2, -1, 0.5])
    parsed = parse_labels(raw)
    assert str(parsed.dtype) == "Int8"
    assert parsed.tolist() == [0, 1, 0, 1, 0, 1, 0, 1, pd.NA, pd.NA, pd.NA, pd.NA, pd.NA, pd.NA]


def test_a_label_column_is_detected_case_insensitively_and_kept_out_of_the_features():
    csv = HEADER.replace("\n", ",Label\n") + "80,10,100,200,0,0\n443,12,150,250,1,1\n22,300,5,5,90,anomaly\n"
    frame, labels, report = validate_labelled(pd.read_csv(io.StringIO(csv)))
    assert list(frame.columns) == list(FEATURE_COLUMNS)
    assert report.label_column == "Label"
    assert "Label" not in report.ignored_columns
    assert labels.tolist() == [0, 1, 1]
    assert report.label_rows_excluded == 0


def test_no_label_column_means_labels_is_none(dataset_file):
    frame, labels, report = load_labelled_csv(dataset_file)
    assert labels is None and report.label_column is None
    assert len(frame) == 120


def test_unrecognised_label_values_are_counted_and_warned_about():
    csv = HEADER.replace("\n", ",label\n") + "80,10,100,200,0,0\n443,12,150,250,1,suspicious\n22,3,5,5,9,1\n"
    _, labels, report = validate_labelled(pd.read_csv(io.StringIO(csv)))
    assert labels.isna().sum() == 1
    assert report.label_rows_excluded == 1
    assert any("label" in w.lower() for w in report.warnings)


def test_labels_stay_aligned_when_invalid_rows_are_dropped():
    csv = HEADER.replace("\n", ",label\n") + "80,10,100,200,0,0\nabc,1,1,1,1,1\n22,300,5,5,90,1\n"
    frame, labels, report = validate_labelled(pd.read_csv(io.StringIO(csv)))
    assert len(frame) == len(labels) == 2
    assert labels.tolist() == [0, 1]  # the rejected middle row took its label with it
    assert report.rows_rejected == 1


def test_a_plain_feature_file_has_no_label_column():
    frame, labels, report = validate_labelled(pd.read_csv(io.StringIO(HEADER + "80,10,100,200,0\n")))
    assert labels is None and report.label_column is None


def test_quality_checks_count_the_documented_problems():
    csv = HEADER + "\n".join(
        [
            "80,10,100,200,0",     # fine
            "80,10,100,200,0",     # duplicate of the first
            "99999,5,1,1,0",       # invalid port
            "443,-3,1,1,0",        # negative
            "443,2.5,1,1,0",       # non-integer
            "443,x,1,1,0",         # text
            "443,,1,1,0",          # blank
            "443,5,1,1,9",         # failed > connections (kept)
        ]
    ) + "\n"
    _, report = load_csv(io.BytesIO(csv.encode()))
    checks = report.checks
    assert set(checks) == set(CHECK_LABELS)
    assert checks["duplicate_rows"] == 1
    assert checks["invalid_port_rows"] == 1
    assert checks["negative_value_rows"] == 1
    assert checks["non_integer_rows"] == 1
    assert checks["text_cells"] == 1
    assert checks["blank_cells"] == 1
    assert checks["failed_exceeds_connections_rows"] == 1
    assert report.rows_in == 8 and report.rows_valid == 3  # duplicate and failed>conn rows are kept, not rejected


def test_existing_two_value_loaders_are_unchanged(dataset_file):
    frame, report = load_dataset(dataset_file, min_rows=10)
    assert len(frame) == 120 and report.rows_valid == 120
