"""Model evaluation that only claims what the data can support.

What this module does
---------------------
* Always: describes the data (feature distributions, class balance if labels exist) and
  runs an *unsupervised stability check*: train on 80 % of the rows, then compare the
  share of rows flagged in the unseen 20 % with the share the contamination setting
  predicts. This is a consistency check. It is **not** an accuracy measurement.
* Only with trustworthy labels (both classes present, at least
  :data:`MIN_LABELLED_PER_CLASS` rows each): a stratified train / validation / test
  split. Contamination and the preprocessing mode are tuned on the validation split.
  Precision, recall, F1, accuracy and the confusion matrix are then reported on the test
  split, which was never used for training or tuning.
* Without labels the result says plainly that true accuracy cannot be established.

The deployed model is never touched: every fit here is a temporary object.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import train_test_split

from .config import FEATURE_COLUMNS
from .features import PREPROCESSING_MODES, prepare_features
from .model import fit_forest

MIN_ROWS_FOR_CHECK = 50
MIN_LABELLED_PER_CLASS = 25
MIN_TEST_ANOMALIES_FOR_CONFIDENCE = 30
TEST_FRACTION = 0.20
VALIDATION_FRACTION = 0.20  # share of the whole labelled set
UNSUPERVISED_HOLDOUT_FRACTION = 0.20
CONTAMINATION_GRID: tuple[float, ...] = (0.01, 0.02, 0.05, 0.10, 0.15, 0.20, 0.30)

LIMITATIONS: tuple[str, ...] = (
    "An Isolation Forest is unsupervised. It flags records that are statistically unusual compared "
    "with the training data. Unusual does not mean malicious, and an attack that looks like normal "
    "traffic will not be flagged.",
    "The contamination setting fixes the score threshold so that about that share of the training "
    "data is flagged. The flag rate on the training data therefore reflects the setting, not "
    "detection ability.",
    "anomaly_score is a relative ranking, not a probability. No calibrated confidence is available, "
    "so none is shown.",
    "Results describe this dataset only. Traffic from another network or another time can behave "
    "differently.",
)


# ---------------------------------------------------------------------------
# Description of the data
# ---------------------------------------------------------------------------


def feature_distributions(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """Summary statistics per feature (all values are plain Python numbers)."""
    rows: list[dict[str, Any]] = []
    for name in FEATURE_COLUMNS:
        series = frame[name].astype("float64")
        q = series.quantile([0.25, 0.5, 0.75, 0.95])
        rows.append(
            {
                "feature": name,
                "min": float(series.min()),
                "p25": float(q.loc[0.25]),
                "median": float(q.loc[0.5]),
                "p75": float(q.loc[0.75]),
                "p95": float(q.loc[0.95]),
                "max": float(series.max()),
                "mean": float(series.mean()),
                "std": float(series.std(ddof=0)),
                "zero_share": float((series == 0).mean()),
            }
        )
    return rows


def summarise_labels(labels: pd.Series | None, label_column: str | None, rows: int) -> dict[str, Any]:
    """Class balance and whether the labels are good enough to evaluate against."""
    if labels is None:
        return {
            "present": False,
            "column": None,
            "labelled_rows": 0,
            "normal": 0,
            "anomalous": 0,
            "anomaly_share": None,
            "excluded_rows": 0,
            "usable": False,
            "reason": (
                "The dataset has no label column. Add a column named 'label' (0 = normal, "
                "1 = anomaly) with verified labels to enable evaluation."
            ),
        }
    known = labels.dropna()
    normal = int((known == 0).sum())
    anomalous = int((known == 1).sum())
    labelled = normal + anomalous
    usable = normal >= MIN_LABELLED_PER_CLASS and anomalous >= MIN_LABELLED_PER_CLASS
    if usable:
        reason = f"{labelled:,} labelled rows with both classes well represented."
    elif labelled == 0:
        reason = "The label column contains no recognisable labels."
    else:
        reason = (
            f"Only {normal} normal and {anomalous} anomalous labelled rows. At least "
            f"{MIN_LABELLED_PER_CLASS} of each are needed before metrics mean anything."
        )
    return {
        "present": True,
        "column": label_column,
        "labelled_rows": labelled,
        "normal": normal,
        "anomalous": anomalous,
        "anomaly_share": (anomalous / labelled) if labelled else None,
        "excluded_rows": int(rows - labelled),
        "usable": usable,
        "reason": reason,
    }


# ---------------------------------------------------------------------------
# Forest helpers
# ---------------------------------------------------------------------------


class _FittedForest:
    """A forest fitted once whose flag threshold can be re-derived for any contamination.

    scikit-learn sets ``offset_`` to the ``100 * contamination`` percentile of the training
    scores and flags records whose ``score_samples - offset_`` is below zero. The trees do
    not depend on contamination, so one fit serves the whole grid. A test checks that this
    reproduces ``IsolationForest(contamination=c)`` exactly.
    """

    def __init__(self, frame: pd.DataFrame, preprocessing: str, n_estimators: int, random_state: int) -> None:
        self.preprocessing = preprocessing
        self.model = fit_forest(
            frame,
            contamination="auto",
            n_estimators=n_estimators,
            random_state=random_state,
            preprocessing=preprocessing,
        )
        self.train_scores = self.model.score_samples(prepare_features(frame, preprocessing))

    def decision(self, frame: pd.DataFrame, contamination: float) -> np.ndarray:
        """Decision values for ``frame``; below zero means flagged."""
        offset = float(np.percentile(self.train_scores, 100.0 * contamination))
        return np.asarray(
            self.model.score_samples(prepare_features(frame, self.preprocessing)) - offset,
            dtype="float64",
        )


def _ratio(numerator: float, denominator: float) -> float | None:
    return float(numerator / denominator) if denominator else None


def _f1(precision: float | None, recall: float | None) -> float | None:
    if precision is None or recall is None or (precision + recall) == 0:
        return None
    return 2 * precision * recall / (precision + recall)


def binary_metrics(y_true: np.ndarray, decision: np.ndarray) -> dict[str, Any]:
    """Metrics for anomaly = 1 where ``decision < 0`` means flagged.

    ``None`` means "undefined" (for example precision when nothing was flagged), never zero.
    """
    flagged = decision < 0
    actual = y_true == 1
    tp = int((flagged & actual).sum())
    fp = int((flagged & ~actual).sum())
    fn = int((~flagged & actual).sum())
    tn = int((~flagged & ~actual).sum())
    total = tp + fp + fn + tn
    precision = _ratio(tp, tp + fp)
    recall = _ratio(tp, tp + fn)
    specificity = _ratio(tn, tn + fp)
    balanced = (
        (recall + specificity) / 2 if recall is not None and specificity is not None else None
    )
    anomaly_score = -decision  # higher = more anomalous, as roc_auc_score expects
    both_classes = 0 < int(actual.sum()) < total
    return {
        "precision": precision,
        "recall": recall,
        "f1": _f1(precision, recall),
        "accuracy": _ratio(tp + tn, total),
        "balanced_accuracy": balanced,
        "roc_auc": float(roc_auc_score(y_true, anomaly_score)) if both_classes else None,
        "average_precision": float(average_precision_score(y_true, anomaly_score)) if both_classes else None,
        "majority_baseline_accuracy": _ratio(max(int(actual.sum()), total - int(actual.sum())), total),
        "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
        "support": {"normal": tn + fp, "anomalous": tp + fn},
        "flag_rate": _ratio(tp + fp, total),
    }


# ---------------------------------------------------------------------------
# The two evaluations
# ---------------------------------------------------------------------------


def unsupervised_check(
    frame: pd.DataFrame, *, contamination: float, n_estimators: int, random_state: int, preprocessing: str
) -> dict[str, Any] | None:
    """Train on 80 %, compare the flag rate on the unseen 20 % with the expected rate."""
    if len(frame) < MIN_ROWS_FOR_CHECK:
        return None
    train, holdout = train_test_split(
        frame, test_size=UNSUPERVISED_HOLDOUT_FRACTION, random_state=random_state
    )
    fitted = _FittedForest(train, preprocessing, n_estimators, random_state)
    train_rate = float((fitted.decision(train, contamination) < 0).mean())
    holdout_decision = fitted.decision(holdout, contamination)
    holdout_rate = float((holdout_decision < 0).mean())
    n = len(holdout)
    margin = 1.96 * float(np.sqrt(contamination * (1 - contamination) / n))
    low, high = max(contamination - margin, 0.0), min(contamination + margin, 1.0)
    within = low <= holdout_rate <= high
    note = (
        "The unseen rows are flagged about as often as the setting predicts, so the model treats "
        "new rows from the same data like the training rows."
        if within
        else "The unseen rows are flagged noticeably more or less often than the setting predicts. "
        "The data may be uneven or drifting, or the sample may be too small to be stable."
    )
    return {
        "train_rows": int(len(train)),
        "holdout_rows": int(n),
        "expected_flag_rate": float(contamination),
        "train_flag_rate": train_rate,
        "holdout_flag_rate": holdout_rate,
        "expected_range": [low, high],
        "within_expected_range": bool(within),
        "holdout_score_min": float(holdout_decision.min()),
        "holdout_score_median": float(np.median(holdout_decision)),
        "holdout_score_max": float(holdout_decision.max()),
        "note": note + " This is a consistency check, not an accuracy measurement.",
    }


def supervised_evaluation(
    frame: pd.DataFrame,
    labels: np.ndarray,
    *,
    contamination: float,
    n_estimators: int,
    random_state: int,
    preprocessing: str,
) -> dict[str, Any]:
    """Stratified 60/20/20 split: tune on validation, report on test."""
    index = np.arange(len(frame))
    rest, test_idx = train_test_split(
        index, test_size=TEST_FRACTION, random_state=random_state, stratify=labels
    )
    train_idx, val_idx = train_test_split(
        rest,
        test_size=VALIDATION_FRACTION / (1 - TEST_FRACTION),
        random_state=random_state,
        stratify=labels[rest],
    )
    train, val, test = frame.iloc[train_idx], frame.iloc[val_idx], frame.iloc[test_idx]
    y_val, y_test = labels[val_idx], labels[test_idx]

    grid_values = sorted({*CONTAMINATION_GRID, round(float(contamination), 4)})
    grid: list[dict[str, Any]] = []
    for mode in PREPROCESSING_MODES:
        fitted = _FittedForest(train, mode, n_estimators, random_state)
        for value in grid_values:
            metrics = binary_metrics(y_val, fitted.decision(val, value))
            grid.append(
                {
                    "preprocessing": mode,
                    "contamination": value,
                    "precision": metrics["precision"],
                    "recall": metrics["recall"],
                    "f1": metrics["f1"],
                    "flag_rate": metrics["flag_rate"],
                }
            )
    # Highest validation F1; ties prefer no preprocessing, then the smaller contamination.
    best = max(
        grid,
        key=lambda r: (r["f1"] or 0.0, 1 if r["preprocessing"] == "none" else 0, -r["contamination"]),
    )

    development = pd.concat([train, val])  # final fits use everything except the test split

    def on_test(mode: str, value: float) -> dict[str, Any]:
        fitted = _FittedForest(development, mode, n_estimators, random_state)
        return {
            **binary_metrics(y_test, fitted.decision(test, value)),
            "preprocessing": mode,
            "contamination": float(value),
        }

    tuned = on_test(best["preprocessing"], best["contamination"])
    current = on_test(preprocessing, contamination)
    warnings: list[str] = []
    test_anomalies = int(tuned["support"]["anomalous"])
    if test_anomalies < MIN_TEST_ANOMALIES_FOR_CONFIDENCE:
        warnings.append(
            f"The test split contains only {test_anomalies} anomalous rows, so every metric is "
            "noisy. Treat the numbers as a rough guide."
        )
    if (tuned["accuracy"] or 0.0) <= (tuned["majority_baseline_accuracy"] or 1.0):
        warnings.append(
            "Accuracy is not above the 'always predict the majority class' baseline. "
            "Look at precision and recall instead."
        )
    tuned_f1, current_f1 = tuned["f1"], current["f1"]
    return {
        "protocol": (
            "Stratified split: 60 % train, 20 % validation, 20 % test. The forest is fitted without "
            "labels. Contamination and preprocessing are chosen by validation F1. The test split is "
            "used once, after the choice, with the forest refitted on train + validation."
        ),
        "split": {"train": int(len(train)), "validation": int(len(val)), "test": int(len(test))},
        "grid": grid,
        "chosen": {
            "preprocessing": best["preprocessing"],
            "contamination": best["contamination"],
            "validation_f1": best["f1"],
        },
        "test_tuned": tuned,
        "test_current": current,
        "f1_gain_over_current": (
            float(tuned_f1 - current_f1) if tuned_f1 is not None and current_f1 is not None else None
        ),
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def evaluate_model(
    frame: pd.DataFrame,
    labels: pd.Series | None = None,
    *,
    label_column: str | None = None,
    source: str = "dataset",
    contamination: float,
    n_estimators: int,
    random_state: int,
    preprocessing: str = "none",
) -> dict[str, Any]:
    """Evaluate the current configuration on ``frame`` (validated, int64 features)."""
    if list(frame.columns) != list(FEATURE_COLUMNS):
        raise ValueError("frame must contain exactly the model features in order.")
    if labels is not None and len(labels) != len(frame):
        raise ValueError("labels must have one entry per row.")

    summary = summarise_labels(labels, label_column, len(frame))
    check = unsupervised_check(
        frame,
        contamination=contamination,
        n_estimators=n_estimators,
        random_state=random_state,
        preprocessing=preprocessing,
    )

    supervised: dict[str, Any] | None = None
    if summary["usable"] and labels is not None:
        known = labels.notna().to_numpy()
        supervised = supervised_evaluation(
            frame.loc[known].reset_index(drop=True),
            labels.loc[known].astype("int64").to_numpy(),
            contamination=contamination,
            n_estimators=n_estimators,
            random_state=random_state,
            preprocessing=preprocessing,
        )

    if supervised is not None:
        conclusion = (
            f"Metrics were computed on {supervised['split']['test']:,} held-out labelled rows that "
            "were not used for training or tuning."
        )
    elif summary["present"]:
        conclusion = "Labels were found but cannot support an evaluation. " + summary["reason"]
    else:
        conclusion = (
            "True accuracy cannot currently be established. There are no ground-truth labels, so there "
            "is nothing to compare the model's flags against. No accuracy, precision, recall or F1 is "
            "reported."
        )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": source,
        "rows": int(len(frame)),
        "configuration": {
            "contamination": float(contamination),
            "n_estimators": int(n_estimators),
            "random_state": int(random_state),
            "preprocessing": preprocessing,
        },
        "distributions": feature_distributions(frame),
        "labels": summary,
        "unsupervised_check": check,
        "supervised": supervised,
        "conclusion": conclusion,
        "limitations": list(LIMITATIONS),
    }
