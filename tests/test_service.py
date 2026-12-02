"""Service layer: evaluation of the server dataset or of uploaded records."""

from __future__ import annotations

from dataclasses import replace

import pytest

from backend.dataset import DatasetError
from backend.model import AnomalyDetector
from backend.schemas import EvaluationRequest, ModelEvaluation, NetworkData
from backend.service import EvaluationTooLarge, run_evaluation


@pytest.fixture
def detector(settings) -> AnomalyDetector:
    d = AnomalyDetector(settings)
    d.train_from_dataset()
    return d


def _records(frame):
    return [NetworkData(**row) for row in frame.to_dict("records")]


def test_server_dataset_evaluation_has_no_metrics_without_labels(detector):
    result = run_evaluation(detector, None)
    assert isinstance(result, ModelEvaluation)
    assert result.supervised is None
    assert result.labels.present is False
    assert "cannot" in result.conclusion.lower()
    assert result.source.startswith("server dataset")
    assert result.rows == 120
    assert result.data_quality.rows_valid == 120
    assert result.configuration.contamination == detector.info()["contamination"]


def test_evaluation_does_not_change_the_deployed_model(detector, typical_record):
    import pandas as pd

    before = detector.info()["trained_at"]
    score = detector.score(pd.DataFrame([typical_record]))["anomaly_score"].iloc[0]
    run_evaluation(detector, None)
    assert detector.info()["trained_at"] == before
    assert detector.score(pd.DataFrame([typical_record]))["anomaly_score"].iloc[0] == score


def test_uploaded_records_with_labels_produce_held_out_metrics(detector, labelled_data):
    frame, labels = labelled_data
    request = EvaluationRequest(records=_records(frame), labels=[None if v is None else int(v) for v in labels])
    result = run_evaluation(detector, request)
    assert result.source == "uploaded dataset"
    assert result.labels.usable is True
    assert result.supervised is not None
    cm = result.supervised.test_tuned.confusion_matrix
    assert cm.tn + cm.fp + cm.fn + cm.tp == result.supervised.split.test
    assert result.data_quality.label_column == "label"


def test_uploaded_records_without_labels_stay_unsupervised(detector, training_frame):
    result = run_evaluation(detector, EvaluationRequest(records=_records(training_frame)))
    assert result.supervised is None and result.labels.present is False


def test_unknown_labels_are_excluded_not_guessed(detector, labelled_data):
    frame, labels = labelled_data
    values = [int(v) for v in labels]
    values[:30] = [None] * 30
    result = run_evaluation(detector, EvaluationRequest(records=_records(frame), labels=values))
    assert result.labels.excluded_rows == 30


def test_too_many_rows_are_refused(settings, training_frame):
    small = replace(settings, max_evaluation_rows=50)
    d = AnomalyDetector(small)
    d.train_from_dataset()
    with pytest.raises(EvaluationTooLarge):
        run_evaluation(d, None)
    with pytest.raises(EvaluationTooLarge):
        run_evaluation(d, EvaluationRequest(records=_records(training_frame)))


def test_a_missing_server_dataset_is_a_dataset_error(settings, tmp_path):
    d = AnomalyDetector(replace(settings, dataset_path=tmp_path / "missing.csv"))
    with pytest.raises(DatasetError):
        run_evaluation(d, None)


def test_request_validation_rejects_mismatched_or_orphan_labels(training_frame):
    records = _records(training_frame.head(5))
    with pytest.raises(ValueError):
        EvaluationRequest(records=records, labels=[0, 1])
    with pytest.raises(ValueError):
        EvaluationRequest(labels=[0, 1])
    with pytest.raises(ValueError):
        EvaluationRequest(records=records, labels=[0, 1, 2, 0, 1])  # 2 is not a label
    with pytest.raises(ValueError):
        EvaluationRequest(records=[])
