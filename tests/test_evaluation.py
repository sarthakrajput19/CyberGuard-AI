"""Model evaluation: honest metrics only, and only when valid labels exist."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from sklearn.ensemble import IsolationForest

from backend.evaluation import (
    CONTAMINATION_GRID,
    MIN_LABELLED_PER_CLASS,
    _FittedForest,
    binary_metrics,
    evaluate_model,
    feature_distributions,
    summarise_labels,
    unsupervised_check,
)
from backend.features import prepare_features

CONFIG = {"contamination": 0.1, "n_estimators": 50, "random_state": 42}


def _keys(value, found=None):
    found = set() if found is None else found
    if isinstance(value, dict):
        for key, item in value.items():
            found.add(key)
            _keys(item, found)
    elif isinstance(value, list):
        for item in value:
            _keys(item, found)
    return found


# ---------------------------------------------------------------- no labels
def test_without_labels_no_accuracy_like_number_is_reported(training_frame):
    result = evaluate_model(training_frame, None, **CONFIG)
    assert result["supervised"] is None
    assert result["labels"]["present"] is False and result["labels"]["usable"] is False
    assert "cannot" in result["conclusion"].lower()
    forbidden = {"accuracy", "precision", "recall", "f1", "roc_auc", "confusion_matrix"}
    assert not (forbidden & _keys(result)), "metrics must not appear without labels"


def test_without_labels_the_stability_check_is_not_called_accuracy(training_frame):
    check = evaluate_model(training_frame, None, **CONFIG)["unsupervised_check"]
    assert check["holdout_rows"] + check["train_rows"] == len(training_frame)
    assert "not an accuracy measurement" in check["note"]
    low, high = check["expected_range"]
    assert 0.0 <= low <= CONFIG["contamination"] <= high <= 1.0


def test_stability_check_needs_enough_rows(training_frame):
    assert unsupervised_check(training_frame.head(30), preprocessing="none", **CONFIG) is None


def test_distributions_cover_every_feature(training_frame):
    rows = feature_distributions(training_frame)
    assert [r["feature"] for r in rows] == list(training_frame.columns)
    for row in rows:
        assert row["min"] <= row["median"] <= row["max"]
        assert 0.0 <= row["zero_share"] <= 1.0


# ---------------------------------------------------------------- with labels
def test_with_labels_metrics_come_from_a_held_out_test_split(labelled_data):
    frame, labels = labelled_data
    result = evaluate_model(frame, labels, label_column="label", **CONFIG)
    sup = result["supervised"]
    assert sup is not None and result["labels"]["usable"] is True
    split = sup["split"]
    assert split["train"] + split["validation"] + split["test"] == len(frame)
    assert split["test"] == pytest.approx(0.2 * len(frame), abs=2)
    for key in ("test_tuned", "test_current"):
        metrics = sup[key]
        cm = metrics["confusion_matrix"]
        assert cm["tn"] + cm["fp"] + cm["fn"] + cm["tp"] == split["test"]
        assert metrics["support"]["normal"] + metrics["support"]["anomalous"] == split["test"]
        for name in ("precision", "recall", "f1", "accuracy"):
            assert metrics[name] is None or 0.0 <= metrics[name] <= 1.0


def test_the_label_split_is_stratified(labelled_data):
    frame, labels = labelled_data
    sup = evaluate_model(frame, labels, label_column="label", **CONFIG)["supervised"]
    share = labels.mean()
    test = sup["test_tuned"]["support"]
    assert test["anomalous"] / (test["normal"] + test["anomalous"]) == pytest.approx(share, abs=0.03)


def test_tuning_uses_validation_scores_not_test_scores(labelled_data):
    frame, labels = labelled_data
    sup = evaluate_model(frame, labels, label_column="label", **CONFIG)["supervised"]
    grid = sup["grid"]
    assert {row["contamination"] for row in grid} >= set(CONTAMINATION_GRID) | {CONFIG["contamination"]}
    best_f1 = max(row["f1"] or 0.0 for row in grid)
    assert sup["chosen"]["validation_f1"] == pytest.approx(best_f1)
    assert any(
        row["f1"] == sup["chosen"]["validation_f1"]
        and row["contamination"] == sup["chosen"]["contamination"]
        and row["preprocessing"] == sup["chosen"]["preprocessing"]
        for row in grid
    )
    assert sup["test_tuned"]["contamination"] == sup["chosen"]["contamination"]


def test_labels_are_never_used_to_fit_or_to_stabilise(labelled_data):
    frame, labels = labelled_data
    with_labels = evaluate_model(frame, labels, label_column="label", **CONFIG)
    without = evaluate_model(frame, None, **CONFIG)
    assert with_labels["unsupervised_check"] == without["unsupervised_check"]
    assert with_labels["distributions"] == without["distributions"]
    shuffled = labels.sample(frac=1.0, random_state=0).reset_index(drop=True)
    again = evaluate_model(frame, shuffled, label_column="label", **CONFIG)
    assert again["unsupervised_check"] == without["unsupervised_check"]


def test_evaluation_is_deterministic(labelled_data):
    frame, labels = labelled_data
    first = evaluate_model(frame, labels, label_column="label", **CONFIG)
    second = evaluate_model(frame, labels, label_column="label", **CONFIG)
    first.pop("generated_at"), second.pop("generated_at")
    assert first == second


def test_log1p_preprocessing_can_be_evaluated(labelled_data):
    frame, labels = labelled_data
    result = evaluate_model(frame, labels, label_column="label", preprocessing="log1p", **CONFIG)
    assert result["configuration"]["preprocessing"] == "log1p"
    assert {row["preprocessing"] for row in result["supervised"]["grid"]} == {"none", "log1p"}


def test_blank_labels_are_excluded_not_guessed(labelled_data):
    frame, labels = labelled_data
    partly = labels.copy()
    partly.iloc[:40] = pd.NA
    result = evaluate_model(frame, partly, label_column="label", **CONFIG)
    assert result["labels"]["excluded_rows"] == 40
    assert result["labels"]["labelled_rows"] == len(frame) - 40
    split = result["supervised"]["split"]
    assert split["train"] + split["validation"] + split["test"] == len(frame) - 40


def test_too_few_labelled_anomalies_means_no_metrics(make_labelled):
    frame, labels = make_labelled(normal=200, anomalous=MIN_LABELLED_PER_CLASS - 1)
    result = evaluate_model(frame, labels, label_column="label", **CONFIG)
    assert result["supervised"] is None
    assert result["labels"]["usable"] is False
    assert str(MIN_LABELLED_PER_CLASS) in result["labels"]["reason"]
    assert "cannot support an evaluation" in result["conclusion"]


def test_a_small_test_split_carries_a_warning(make_labelled):
    frame, labels = make_labelled(normal=300, anomalous=30)
    sup = evaluate_model(frame, labels, label_column="label", **CONFIG)["supervised"]
    assert any("only" in w and "anomalous" in w for w in sup["warnings"])


def test_accuracy_is_compared_with_the_majority_baseline(labelled_data):
    rng = np.random.default_rng(0)
    frame = labelled_data[0]
    random_labels = pd.Series(rng.permutation([0] * 300 + [1] * 60), dtype="Int8")  # unrelated to features
    sup = evaluate_model(frame, random_labels, label_column="label", **CONFIG)["supervised"]
    metrics = sup["test_tuned"]
    assert metrics["majority_baseline_accuracy"] == pytest.approx(300 / 360, abs=0.02)
    warned = any("majority" in w for w in sup["warnings"])
    assert warned == ((metrics["accuracy"] or 0.0) <= metrics["majority_baseline_accuracy"])
    assert warned, "labels unrelated to the features must not look like a good model"


def test_label_length_mismatch_is_rejected(labelled_data):
    frame, labels = labelled_data
    with pytest.raises(ValueError):
        evaluate_model(frame, labels.iloc[:-1], **CONFIG)


def test_frame_must_have_exactly_the_model_features(training_frame):
    with pytest.raises(ValueError):
        evaluate_model(training_frame.assign(extra=1), None, **CONFIG)


def test_summarise_labels_without_a_column():
    summary = summarise_labels(None, None, 100)
    assert summary["present"] is False and summary["anomaly_share"] is None


# ---------------------------------------------------------------- building blocks
def test_binary_metrics_known_values():
    y = np.array([1, 1, 1, 0, 0, 0, 0, 0])
    decision = np.array([-1, -1, 1, -1, 1, 1, 1, 1], dtype=float)  # flags rows 0, 1, 3
    metrics = binary_metrics(y, decision)
    assert metrics["confusion_matrix"] == {"tn": 4, "fp": 1, "fn": 1, "tp": 2}
    assert metrics["precision"] == pytest.approx(2 / 3)
    assert metrics["recall"] == pytest.approx(2 / 3)
    assert metrics["f1"] == pytest.approx(2 / 3)
    assert metrics["accuracy"] == pytest.approx(6 / 8)
    assert metrics["majority_baseline_accuracy"] == pytest.approx(5 / 8)
    assert metrics["balanced_accuracy"] == pytest.approx((2 / 3 + 4 / 5) / 2)


def test_undefined_metrics_are_none_never_zero():
    y = np.array([1, 0, 0, 0])
    nothing_flagged = binary_metrics(y, np.array([1.0, 1.0, 1.0, 1.0]))
    assert nothing_flagged["precision"] is None and nothing_flagged["f1"] is None
    assert nothing_flagged["recall"] == 0.0  # defined: 0 of 1 anomalies found
    one_class = binary_metrics(np.zeros(4, dtype=int), np.array([-1.0, 1.0, 1.0, 1.0]))
    assert one_class["roc_auc"] is None and one_class["recall"] is None


@pytest.mark.parametrize("contamination", [0.01, 0.05, 0.1, 0.2, 0.3])
def test_percentile_offset_matches_a_real_isolation_forest(training_frame, contamination):
    """One fit serves the whole contamination grid: verified against sklearn itself."""
    fitted = _FittedForest(training_frame, "none", n_estimators=60, random_state=3)
    mine = fitted.decision(training_frame, contamination) < 0
    real = IsolationForest(n_estimators=60, contamination=contamination, random_state=3).fit(
        prepare_features(training_frame, "none")
    )
    assert np.array_equal(mine, real.predict(prepare_features(training_frame, "none")) == -1)
