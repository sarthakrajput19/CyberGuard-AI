"""Model input preparation."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backend.config import FEATURE_COLUMNS
from backend.features import LOG_COLUMNS, PREPROCESSING_MODES, prepare_features


def test_none_keeps_values_and_returns_float64_in_feature_order(training_frame):
    shuffled = training_frame[list(reversed(FEATURE_COLUMNS))]
    prepared = prepare_features(shuffled, "none")
    assert list(prepared.columns) == list(FEATURE_COLUMNS)
    assert all(str(d) == "float64" for d in prepared.dtypes)
    pd.testing.assert_frame_equal(prepared, training_frame.astype("float64"))


def test_log1p_transforms_counts_and_bytes_but_not_the_port(training_frame):
    prepared = prepare_features(training_frame, "log1p")
    assert np.array_equal(prepared["port"], training_frame["port"].astype(float))
    for column in LOG_COLUMNS:
        assert np.allclose(prepared[column], np.log1p(training_frame[column]))


def test_does_not_modify_its_input(training_frame):
    before = training_frame.copy()
    prepare_features(training_frame, "log1p")
    pd.testing.assert_frame_equal(training_frame, before)


def test_unknown_mode_is_rejected(training_frame):
    with pytest.raises(ValueError, match="Unknown preprocessing"):
        prepare_features(training_frame, "zscore")


def test_missing_columns_and_bad_values_are_rejected(training_frame):
    with pytest.raises(ValueError, match="Missing feature columns"):
        prepare_features(training_frame.drop(columns=["port"]))
    broken = training_frame.astype("float64")
    broken.iloc[0, 1] = np.nan
    with pytest.raises(ValueError, match="non-finite"):
        prepare_features(broken)
    negative = training_frame.copy()
    negative.iloc[0, 1] = -1
    with pytest.raises(ValueError, match="non-negative"):
        prepare_features(negative, "log1p")


def test_modes_are_the_documented_pair():
    assert PREPROCESSING_MODES == ("none", "log1p")
