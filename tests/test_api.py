"""HTTP API tests.

These need ``fastapi`` and ``httpx`` (``pip install -r requirements-dev.txt``) and are
skipped automatically when either is missing.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from backend.config import FEATURE_COLUMNS  # noqa: E402
from backend.main import create_app  # noqa: E402


@pytest.fixture
def client(settings):
    app = create_app(settings)
    with TestClient(app) as test_client:  # entering the context runs startup (model training)
        yield test_client


def assert_envelope(body: dict, success: bool) -> None:
    assert set(body) == {"success", "data", "error"}
    assert body["success"] is success
    assert (body["error"] is None) is success


# ------------------------------------------------------------------- startup
def test_backend_starts_and_model_is_ready(client):
    assert client.app.state.detector.is_ready


def test_health_check(client):
    response = client.get("/health")
    body = response.json()
    assert response.status_code == 200
    assert_envelope(body, True)
    assert body["data"]["status"] == "ok" and body["data"]["model_ready"] is True
    assert body["data"]["dataset_found"] is True


def test_health_reports_the_largest_batch_the_api_accepts(client, settings):
    """The dashboard sizes its scan requests from this value, so it must match the enforced limit."""
    assert client.get("/health").json()["data"]["max_batch_size"] == settings.max_batch_size
    oversized = {"records": [{"port": 80, "connections": 1, "bytes_sent": 1, "bytes_received": 1, "failed_connections": 0}] * (settings.max_batch_size + 1)}
    response = client.post("/predict/batch", json=oversized)
    assert response.status_code == 413 and response.json()["error"]["code"] == "batch_too_large"


def test_root_and_ready_endpoints(client):
    assert client.get("/").json()["data"]["name"] == "CyberGuard AI API"
    assert client.get("/ready").status_code == 200


def test_unready_backend_reports_degraded_and_refuses_predictions(settings, tmp_path, typical_record):
    broken = replace(settings, dataset_path=tmp_path / "missing.csv")
    with TestClient(create_app(broken)) as test_client:
        health = test_client.get("/health")
        assert health.status_code == 200
        assert health.json()["data"]["status"] == "degraded"
        assert health.json()["data"]["dataset_found"] is False
        assert test_client.get("/ready").status_code == 503
        response = test_client.post("/predict", json=typical_record)
        assert response.status_code == 503
        assert_envelope(response.json(), False)
        assert response.json()["error"]["code"] == "model_not_ready"


# ---------------------------------------------------------------- prediction
def test_predict_normal_record(client, typical_record):
    response = client.post("/predict", json=typical_record)
    body = response.json()
    assert response.status_code == 200
    assert_envelope(body, True)
    data = body["data"]
    assert data["record"] == typical_record
    assert data["detection"]["prediction"] == "Normal Traffic" and data["detection"]["is_anomaly"] is False
    assert data["detection"]["anomaly_score"] > 0
    assert data["rule_based"]["level"] == "Low"


def test_predict_anomalous_record(client, extreme_record):
    data = client.post("/predict", json=extreme_record).json()["data"]
    assert data["detection"]["prediction"] == "Anomaly Detected"
    assert data["detection"]["anomaly_score"] < 0
    assert data["rule_based"]["level"] == "High"


def test_batch_prediction(client, typical_record, extreme_record):
    response = client.post("/predict/batch", json={"records": [typical_record, extreme_record]})
    data = response.json()["data"]
    assert response.status_code == 200
    assert data["summary"] == {"total": 2, "anomalies": 1, "normal": 1}
    assert [r["detection"]["is_anomaly"] for r in data["results"]] == [False, True]


def test_batch_limits(client, typical_record):
    too_many = client.post("/predict/batch", json={"records": [typical_record] * 51})
    assert too_many.status_code == 413 and too_many.json()["error"]["code"] == "batch_too_large"
    assert client.post("/predict/batch", json={"records": []}).status_code == 422


# ---------------------------------------------------------- invalid input
@pytest.mark.parametrize(
    "mutation",
    [
        {"port": 0},
        {"port": 70_000},
        {"connections": -1},
        {"bytes_sent": -5},
        {"failed_connections": "many"},
        {"connections": 1.5},
        {"bytes_received": None},
        {"unexpected": 1},
    ],
)
def test_invalid_values_are_rejected_with_a_clear_error(client, typical_record, mutation):
    response = client.post("/predict", json={**typical_record, **mutation})
    body = response.json()
    assert response.status_code == 422
    assert_envelope(body, False)
    assert body["error"]["code"] == "validation_error"
    assert body["error"]["details"] and "field" in body["error"]["details"][0]


def test_missing_field_is_rejected(client, typical_record):
    record = dict(typical_record)
    del record["bytes_sent"]
    response = client.post("/predict", json=record)
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "bytes_sent"


def test_malformed_json_and_wrong_method_use_the_same_envelope(client):
    bad = client.post("/predict", content="{not json", headers={"Content-Type": "application/json"})
    assert bad.status_code == 422
    assert_envelope(bad.json(), False)
    wrong_method = client.get("/predict")
    assert wrong_method.status_code == 405
    assert_envelope(wrong_method.json(), False)
    assert client.get("/nope").status_code == 404


def test_unexpected_server_error_is_hidden_behind_a_500_envelope(settings, typical_record, monkeypatch):
    app = create_app(settings)

    def explode(*_args, **_kwargs):
        raise RuntimeError("secret internal detail")

    with TestClient(app, raise_server_exceptions=False) as test_client:
        monkeypatch.setattr(app.state.detector, "score", explode)
        response = test_client.post("/predict", json=typical_record)
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "secret" not in response.text


# ---------------------------------------------------------------- model admin
def test_model_info_matches_the_feature_contract(client):
    data = client.get("/model/info").json()["data"]
    assert data["features"] == list(FEATURE_COLUMNS)
    assert data["ready"] is True and data["algorithm"] == "IsolationForest"
    assert "not a probability" in data["score_interpretation"]


def test_retrain_with_overrides_and_validation(client):
    data = client.post("/model/train", json={"contamination": 0.2, "n_estimators": 40}).json()["data"]
    assert (data["contamination"], data["n_estimators"]) == (0.2, 40)
    assert client.post("/model/train").status_code == 200  # body is optional
    assert client.post("/model/train", json={"contamination": 0.9}).status_code == 422


def test_retrain_accepts_preprocessing_and_rejects_unknown_modes(client):
    data = client.post("/model/train", json={"preprocessing": "log1p"}).json()["data"]
    assert data["preprocessing"] == "log1p"
    assert client.get("/model/info").json()["data"]["preprocessing"] == "log1p"
    assert client.post("/model/train", json={"preprocessing": "zscore"}).status_code == 422


# ------------------------------------------------------------------ evaluation
def test_evaluate_server_dataset_without_labels_reports_no_accuracy(client):
    response = client.post("/model/evaluate")
    body = response.json()
    assert response.status_code == 200
    assert_envelope(body, True)
    data = body["data"]
    assert data["supervised"] is None
    assert data["labels"]["present"] is False
    assert "cannot" in data["conclusion"].lower()
    assert data["data_quality"]["rows_valid"] == data["rows"] == 120


def test_evaluate_uploaded_records_with_labels(client, labelled_data):
    frame, labels = labelled_data
    body = {"records": frame.to_dict("records"), "labels": [int(v) for v in labels]}
    response = client.post("/model/evaluate", json=body)
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["labels"]["usable"] is True
    assert data["supervised"]["split"]["test"] > 0
    assert 0.0 <= data["supervised"]["test_tuned"]["recall"] <= 1.0


def test_evaluate_does_not_retrain_the_model(client):
    before = client.get("/model/info").json()["data"]["trained_at"]
    client.post("/model/evaluate")
    assert client.get("/model/info").json()["data"]["trained_at"] == before


def test_evaluate_validation_errors(client, typical_record):
    assert client.post("/model/evaluate", json={"labels": [0, 1]}).status_code == 422
    assert client.post("/model/evaluate", json={"records": [typical_record], "labels": [0, 1]}).status_code == 422
    assert client.post("/model/evaluate", json={"records": [typical_record], "labels": [3]}).status_code == 422
    assert client.post("/model/evaluate", json={"records": []}).status_code == 422


def test_evaluate_refuses_oversized_data_with_413(settings, training_frame):
    with TestClient(create_app(replace(settings, max_evaluation_rows=50))) as small:
        response = small.post("/model/evaluate")
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "evaluation_too_large"


def test_evaluate_with_a_missing_dataset_is_409(settings, tmp_path):
    with TestClient(create_app(replace(settings, dataset_path=tmp_path / "missing.csv"))) as broken:
        response = broken.post("/model/evaluate")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "dataset_error"


# ------------------------------------------------------------ network snapshot
def test_network_snapshot_shape(client):
    response = client.get("/network/snapshot", params={"limit": 20})
    if response.status_code == 503:
        pytest.skip("The operating system refused access to the connection table.")
    data = response.json()["data"]
    assert response.status_code == 200
    assert {"summary", "tcp_state_counts", "connections", "metric_availability", "interfaces"} <= set(data)
    assert len(data["connections"]) <= 20
    assert any(not m["available"] for m in data["metric_availability"])
    assert client.get("/network/snapshot", params={"limit": 0}).status_code == 422
