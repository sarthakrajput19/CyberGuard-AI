"""Isolation Forest behaviour, persistence, scoring service and rule-based severity."""

from __future__ import annotations

from dataclasses import replace

import pandas as pd
import pytest

from backend.config import FEATURE_COLUMNS
from backend.dataset import DatasetError
from backend.model import AnomalyDetector, ModelNotReadyError
from backend.rules import assess_severity
from backend.schemas import NetworkData
from backend.service import predict_batch, predict_records


@pytest.fixture
def detector(settings) -> AnomalyDetector:
    d = AnomalyDetector(settings)
    d.train_from_dataset()
    return d


def test_schema_field_order_matches_feature_columns():
    assert tuple(NetworkData.model_fields) == FEATURE_COLUMNS


def test_detector_is_not_ready_before_training(settings, typical_record):
    d = AnomalyDetector(settings)
    assert not d.is_ready and d.info()["ready"] is False
    with pytest.raises(ModelNotReadyError):
        d.score(pd.DataFrame([typical_record]))


def test_training_records_metadata(detector, settings):
    info = detector.info()
    assert info["ready"] and info["algorithm"] == "IsolationForest"
    assert info["features"] == list(FEATURE_COLUMNS)
    assert info["training_rows"] == 120 and info["rows_rejected"] == 0
    assert info["contamination"] == settings.contamination
    assert len(info["dataset_sha256"]) == 64


def test_typical_record_is_normal_and_extreme_record_is_anomalous(detector, typical_record, extreme_record):
    scored = detector.score(pd.DataFrame([typical_record, extreme_record]))
    assert list(scored["is_anomaly"]) == [False, True]
    assert scored["anomaly_score"].iloc[0] > 0 > scored["anomaly_score"].iloc[1]


def test_is_anomaly_agrees_with_sklearn_predict(detector, training_frame):
    sklearn_flags = detector._model.predict(training_frame.astype("float64")) == -1
    assert list(detector.score(training_frame)["is_anomaly"]) == list(sklearn_flags)


def test_contamination_flags_about_that_share_of_training_data(detector, training_frame, settings):
    share = detector.score(training_frame)["is_anomaly"].mean()
    assert abs(share - settings.contamination) <= 0.05


def test_column_order_does_not_change_scores(detector, typical_record):
    ordered = pd.DataFrame([typical_record])[list(FEATURE_COLUMNS)]
    shuffled = ordered[list(reversed(FEATURE_COLUMNS))]
    assert detector.score(ordered)["anomaly_score"].iloc[0] == detector.score(shuffled)["anomaly_score"].iloc[0]


def test_scoring_rejects_missing_columns_and_missing_values(detector, typical_record):
    frame = pd.DataFrame([typical_record])
    with pytest.raises(ValueError, match="Missing feature columns"):
        detector.score(frame.drop(columns=["bytes_sent"]))
    with pytest.raises(ValueError, match="non-finite"):
        detector.score(frame.assign(bytes_sent=float("nan")))


def test_training_is_deterministic(settings):
    a, b = AnomalyDetector(settings), AnomalyDetector(settings)
    a.train_from_dataset()
    b.train_from_dataset()
    probe = pd.DataFrame([{"port": 80, "connections": 10, "bytes_sent": 500, "bytes_received": 900, "failed_connections": 0}])
    assert a.score(probe)["anomaly_score"].iloc[0] == b.score(probe)["anomaly_score"].iloc[0]


def test_hyperparameter_overrides_and_validation(detector):
    meta = detector.train_from_dataset(contamination=0.2, n_estimators=50)
    assert (meta.contamination, meta.n_estimators) == (0.2, 50)
    with pytest.raises(ValueError):
        detector.train_from_dataset(contamination=0.9)


def test_saved_model_is_reloaded_without_retraining(detector, settings, typical_record):
    first = detector.info()
    fresh = AnomalyDetector(settings)
    fresh.load_or_train()
    assert fresh.info()["trained_at"] == first["trained_at"]
    frame = pd.DataFrame([typical_record])
    assert fresh.score(frame)["anomaly_score"].iloc[0] == detector.score(frame)["anomaly_score"].iloc[0]


def test_changed_dataset_forces_retraining(detector, settings, dataset_file, tmp_path):
    changed = tmp_path / "changed.csv"
    changed.write_text(dataset_file.read_text() + "80,10,1000,2000,0\n")
    fresh = AnomalyDetector(replace(settings, dataset_path=changed))
    fresh.load_or_train()
    assert fresh.info()["training_rows"] == 121
    assert fresh.info()["dataset_sha256"] != detector.info()["dataset_sha256"]


def test_changed_hyperparameters_force_retraining(detector, settings):
    fresh = AnomalyDetector(replace(settings, n_estimators=30))
    fresh.load_or_train()
    assert fresh.info()["n_estimators"] == 30


def test_corrupt_model_file_is_ignored(settings):
    settings.model_path.write_bytes(b"this is not a pickle")
    d = AnomalyDetector(settings)
    d.load_or_train()
    assert d.is_ready


def test_missing_dataset_leaves_detector_not_ready(settings, tmp_path):
    d = AnomalyDetector(replace(settings, dataset_path=tmp_path / "missing.csv"))
    with pytest.raises(DatasetError, match="not found"):
        d.load_or_train()
    assert not d.is_ready


def test_too_small_dataset_is_rejected(settings, tmp_path):
    small = tmp_path / "small.csv"
    small.write_text("port,connections,bytes_sent,bytes_received,failed_connections\n80,1,2,3,0\n")
    with pytest.raises(DatasetError, match="at least"):
        AnomalyDetector(replace(settings, dataset_path=small)).train_from_dataset()


# ---------------------------------------------------------------- service layer
def test_prediction_keeps_model_output_and_rule_severity_separate(detector, typical_record, extreme_record):
    normal, anomalous = predict_records(detector, [NetworkData(**typical_record), NetworkData(**extreme_record)])
    assert normal.detection.prediction == "Normal Traffic" and normal.rule_based.level == "Low"
    assert anomalous.detection.prediction == "Anomaly Detected" and anomalous.rule_based.level == "High"
    assert anomalous.detection.is_anomaly is True and anomalous.detection.anomaly_score < 0


def test_model_and_rule_are_independent_signals(detector):
    many_failures = NetworkData(port=443, connections=20, bytes_sent=30_000, bytes_received=45_000, failed_connections=12)
    big_transfer = NetworkData(port=443, connections=20, bytes_sent=5_000_000, bytes_received=45_000, failed_connections=0)
    failures, transfer = predict_records(detector, [many_failures, big_transfer])
    # The rule looks only at failed_connections, the forest looks at all five features.
    assert (failures.rule_based.level, failures.detection.is_anomaly) == ("High", False)
    assert (transfer.rule_based.level, transfer.detection.is_anomaly) == ("Low", True)


def test_scores_saturate_outside_the_training_range(detector, typical_record):
    """Known limitation: trees only split inside the training range, so a value far beyond the
    largest training value scores the same as the largest training value."""
    at_edge = pd.DataFrame([{**typical_record, "failed_connections": 3}])  # training max is 3
    far_beyond = pd.DataFrame([{**typical_record, "failed_connections": 3_000}])
    assert detector.score(at_edge)["anomaly_score"].iloc[0] == detector.score(far_beyond)["anomaly_score"].iloc[0]


def test_batch_summary_adds_up(detector, typical_record, extreme_record):
    records = [NetworkData(**typical_record)] * 3 + [NetworkData(**extreme_record)] * 2
    batch = predict_batch(detector, records)
    assert (batch.summary.total, batch.summary.anomalies, batch.summary.normal) == (5, 2, 3)
    assert [r.record for r in batch.results] == records


@pytest.mark.parametrize(
    ("failed", "level"), [(0, "Low"), (4, "Low"), (5, "Medium"), (9, "Medium"), (10, "High"), (500, "High")]
)
def test_rule_based_severity_thresholds(failed, level):
    assert assess_severity(failed).level == level


# ------------------------------------------------------------- preprocessing
def test_default_preprocessing_is_none_and_is_recorded(detector):
    assert detector.info()["preprocessing"] == "none"


def test_log1p_model_is_trained_scored_and_persisted(settings, typical_record, extreme_record):
    d = AnomalyDetector(settings)
    meta = d.train_from_dataset(preprocessing="log1p")
    assert meta.preprocessing == "log1p"
    scores = d.score(pd.DataFrame([typical_record, extreme_record]))
    assert scores["anomaly_score"].iloc[0] > scores["anomaly_score"].iloc[1]
    reloaded = AnomalyDetector(replace(settings, preprocessing="log1p"))  # settings must match the saved model
    reloaded.load_or_train()
    assert reloaded.info()["preprocessing"] == "log1p"
    assert reloaded.info()["trained_at"] == d.info()["trained_at"]


def test_changing_the_preprocessing_setting_forces_retraining(settings):
    AnomalyDetector(settings).train_from_dataset(preprocessing="log1p")
    fresh = AnomalyDetector(replace(settings, preprocessing="none"))
    fresh.load_or_train()
    assert fresh.info()["preprocessing"] == "none"


def test_unknown_preprocessing_is_rejected(detector):
    with pytest.raises(ValueError):
        detector.train_from_dataset(preprocessing="zscore")


def test_an_older_model_file_without_the_preprocessing_field_still_loads(detector, settings):
    import joblib

    bundle = joblib.load(settings.model_path)
    assert isinstance(bundle["metadata"], dict) and "preprocessing" in bundle["metadata"]
    del bundle["metadata"]["preprocessing"]  # what a v2 model file looks like
    joblib.dump(bundle, settings.model_path)
    fresh = AnomalyDetector(settings)
    fresh.load_or_train()
    assert fresh.is_ready
    assert fresh.info()["trained_at"] == detector.info()["trained_at"]  # loaded, not retrained
    assert fresh.info()["preprocessing"] == "none"
