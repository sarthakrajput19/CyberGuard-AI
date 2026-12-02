"""Feature preparation shared by training, scoring and evaluation.

Two modes exist and the choice is recorded in the model metadata:

``none``
    The five validated integer columns are used as they are. This is the default.
    Affine scaling (``StandardScaler`` and friends) is deliberately not offered: an
    Isolation Forest picks split points uniformly between the minimum and maximum
    of a feature, so multiplying or shifting a feature changes nothing.

``log1p``
    ``log(1 + x)`` is applied to the count and byte columns (not to ``port``, which
    is an identifier and not a magnitude). Unlike scaling, this is a non-linear
    transform and it *does* change which records get isolated, because heavy-tailed
    byte counts become more evenly spread. Whether that helps can only be judged
    with labelled data, so the evaluation module compares both modes on a
    validation split and the default stays ``none``.
"""

from __future__ import annotations

from typing import Literal

import numpy as np
import pandas as pd

from .config import FEATURE_COLUMNS

Preprocessing = Literal["none", "log1p"]
PREPROCESSING_MODES: tuple[str, ...] = ("none", "log1p")

#: Columns that ``log1p`` is applied to. ``port`` is intentionally excluded.
LOG_COLUMNS: tuple[str, ...] = (
    "connections",
    "bytes_sent",
    "bytes_received",
    "failed_connections",
)


def prepare_features(frame: pd.DataFrame, mode: str = "none") -> pd.DataFrame:
    """Return the model input: ``FEATURE_COLUMNS`` in order, as float64.

    Selecting by name and re-ordering here means the caller's column order can never
    change a result. ``mode`` must be one of :data:`PREPROCESSING_MODES`.
    """
    if mode not in PREPROCESSING_MODES:
        raise ValueError(f"Unknown preprocessing mode {mode!r}; use one of {PREPROCESSING_MODES}.")
    missing = [c for c in FEATURE_COLUMNS if c not in frame.columns]
    if missing:
        raise ValueError("Missing feature columns: " + ", ".join(missing))
    features = frame.loc[:, list(FEATURE_COLUMNS)].astype("float64")
    if not np.isfinite(features.to_numpy()).all():
        raise ValueError("Features contain missing or non-finite values.")
    if mode == "log1p":
        if (features.loc[:, list(LOG_COLUMNS)].to_numpy() < 0).any():
            raise ValueError("log1p preprocessing needs non-negative counts and bytes.")
        features.loc[:, list(LOG_COLUMNS)] = np.log1p(features.loc[:, list(LOG_COLUMNS)])
    return features
